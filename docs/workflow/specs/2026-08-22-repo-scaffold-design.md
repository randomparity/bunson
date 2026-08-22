# Repository scaffold and verification design

## Status and authority

This specification implements [issue #4](https://github.com/randomparity/bunson/issues/4)
under scope token `q4-5cbc0cc6`. It is governed by accepted
[ADR 0027](../../adr/0027-arch-portable-control-plane.md): the control plane supports
x86_64 and ppc64le, uses Psycopg 3's binary distribution through SQLAlchemy's async
dialect, and does not install `asyncpg` or `uvloop`.

The container image is excluded and remains owned by issue #5. Domain routes, worker
implementations, and application migrations are also outside this scaffold.

## Goal

A fresh checkout with `uv`, `just`, Git, Docker, actionlint 1.7.12, and zizmor 1.29.0 can
run `uv sync --frozen --python 3.13` to install Python and the locked Python development
environment, then run one `just verify` recipe. That recipe is the only command
invoked by both CI and the repository's prek hooks, preventing the two gates from drifting.

The installed package exposes a FastAPI application with a lifespan boundary that owns a
future set of background workers, validated runtime settings, and SQLAlchemy 2 asynchronous
Postgres wiring. Alembic is configured from the same metadata and URL conventions. Tests
exercise the application without a database and exercise a real Postgres connection through
a fixture that accepts CI's database URL or starts an isolated Testcontainers instance.

## Components and contracts

### Runtime settings

`bunson.config.Settings` is a `pydantic-settings` model with the `BUNSON_` environment
prefix. `database_url` defaults to a local Psycopg async URL and must use
`postgresql+psycopg`. `load_settings()` is cached so process-wide consumers agree on one
validated configuration object; tests clear the cache before and after environment changes.
Validation failures remain Pydantic errors and identify the invalid setting.

### Database seam

`bunson.database.create_database_engine(database_url)` returns an SQLAlchemy
`AsyncEngine`. It rejects non-Psycopg URLs before allocating resources. The module exports
one empty declarative `Base` for Alembic and later models, but does not open a connection at
import time. `alembic/env.py` imports that metadata and derives its URL from `Settings`,
keeping runtime and migration configuration aligned.

### Application lifespan

`bunson.app.create_app()` returns a FastAPI application. Its lifespan owns a
`WorkerSupervisor`, starts it before yielding control, and always stops it on shutdown.
If startup raises after partial allocation, the application invokes the supervisor's
idempotent `stop()` and never begins serving. A cleanup failure is attached as a note while
the original startup exception remains primary.
The initial supervisor is deliberately inert: it defines the ownership seam without
inventing workers or scheduling behavior. A `GET /healthz` route returns a fixed readiness
document and performs no database I/O, so process health is observable while database-aware
readiness remains a later feature.

### Postgres fixture

The session fixture uses `TEST_DATABASE_URL` when supplied. Otherwise it starts
`postgres:17-alpine` with Testcontainers and translates the resulting synchronous URL to
the `postgresql+psycopg` async dialect. It creates and disposes an engine and proves the
connection with `SELECT 1`. Container cleanup belongs to Testcontainers' context manager;
engine cleanup occurs in a `finally` block.

### Verification and installation

The project targets Python `>=3.11` as already declared by the architecture design and is
developed with Python 3.13. Runtime and development dependencies are exactly pinned in
`pyproject.toml` and transitively locked in `uv.lock`. The lock must select Psycopg's
portable binary distribution and contain neither `asyncpg` nor `uvloop`. Issue #5 owns the
ppc64le lock-audit enforcement alongside the container build.

`just verify` runs, in order: Ruff lint and format checking, ty type checking, a
detect-secrets scan over tracked files, actionlint, zizmor, and pytest. Python-based tools
with portable wheels are installed from the
locked development group and invoked through `uv run`. Actionlint and zizmor stay outside
the Python lock because their published artifacts do not support ppc64le; the documented
prerequisite commands and CI install their exact versions from their native Go and Rust
sources. Each verification command is spelled only in the justfile. CI installs pinned
`uv`, `just`, actionlint, and zizmor, starts Postgres, and invokes `just verify` on Python
3.11 and 3.13. The prek configuration has one
repository-local hook whose entry is also only `just verify`.

The existing records workflow remains an independent required gate. The new workflow does
not replace or duplicate it.

## Failure behavior

- Invalid configuration fails at settings construction with the offending field named.
- A non-Psycopg database URL fails before SQLAlchemy creates an engine.
- A missing local Docker daemon makes the Postgres fixture fail with Testcontainers'
  actionable connection error; CI supplies `TEST_DATABASE_URL` and does not need Docker.
- Any verification arm stops `just verify` immediately and preserves that tool's output.
- The CI job has read-only contents permission, pins actions by full SHA, and stores no
  credentials after checkout.

## Security and trust boundaries

This change adds dependencies, an environment-configured database destination, a CI
workflow, and an HTTP health endpoint.

- A local operator controls `BUNSON_DATABASE_URL` and `TEST_DATABASE_URL`. Pydantic parses
  the values and the database factory restricts the SQLAlchemy driver to Psycopg; database
  authentication and authorization remain Postgres responsibilities. Errors may identify
  the setting or driver but must not log the URL or credentials.
- An unauthenticated network client can reach `/healthz`. The fixed response discloses only
  process readiness and accepts no input. Authentication and application routes are later
  milestones.
- Pull-request code controls test execution in CI. The workflow uses no secrets, grants
  only `contents: read`, disables persisted checkout credentials, and pins third-party
  actions to immutable SHAs. The official uv setup action is pinned to a full commit SHA
  and installs the exact uv version; CI never pipes a mutable remote installer into a shell.
- Dependency metadata crosses from PyPI into the lock. Exact direct pins, the committed
  lock, and secret scanning govern this boundary here; issue #5 owns enforcement of ADR
  0027's ppc64le artifact audit. Actionlint and zizmor are exact native-tool pins installed
  outside the Python lock. Package provenance beyond those controls is out of scope.

Container hardening, production database credentials, authorization, TLS, and deployed
network exposure are out of scope because issue #4 creates no deployment artifact.

## Tests and acceptance

- Settings tests cover defaults, environment overrides, and rejection of the wrong driver.
- Database tests prove wrong-driver rejection and a real Psycopg async `SELECT 1` against
  the Postgres fixture.
- Lifespan tests prove start-before-service and stop-on-normal-exit and startup failure;
  the startup-failure test uses a partially started supervisor, proves cleanup occurs,
  service never begins, and the startup error remains primary when cleanup also fails; the
  health test checks the fixed response.
- Configuration tests parse `pyproject.toml`, the justfile, workflow, hook config, and lock
  to prove exact pins, the single-recipe invocation, required verification arms, and the
  absence of `asyncpg` and `uvloop`.
- A clone of the exact committed branch head, containing no authoring-worktree state,
  installs the frozen environment and passes the full recipe on Python 3.11 and 3.13. The
  existing record checker commands also pass. CI must be green and the PR mergeable.

## Considered approaches

The selected approach keeps database creation explicit and makes the inert supervisor an
injected application dependency. This gives tests lifecycle visibility without global
engines or hidden background state.

- A global engine created at import time was rejected because configuration imports would
  allocate resources and tests could not reliably isolate disposal.
- A second shell script shared by CI and hooks was rejected because `just verify` is the
  required public recipe; another indirection would create a second gate surface.
- A Docker Compose service for all local verification was rejected because only the
  database test needs Postgres; Testcontainers owns isolated lifecycle while CI can use its
  native service container.
