# Repository scaffold implementation plan

## Goal and architecture

Build the installable Bunson FastAPI skeleton and one non-duplicated verification gate.
Runtime settings feed an explicit SQLAlchemy async-engine factory and Alembic metadata;
FastAPI lifespan owns an injectable, initially inert worker supervisor. A real Postgres
fixture uses CI's service URL or an isolated local Testcontainers instance.

Tech stack: Python 3.13 development runtime with project floor Python 3.11, uv/uv-build,
FastAPI, Pydantic Settings, SQLAlchemy 2, Alembic, Psycopg 3 binary, pytest, Ruff, ty,
detect-secrets, actionlint, zizmor, prek, and just.

## Global constraints

- Support x86_64 and ppc64le. Use `psycopg[binary]` through SQLAlchemy's async Psycopg
  dialect. Do not depend on `asyncpg` or install or enable `uvloop`.
- Direct dependencies are exact pins resolved from PyPI on 2026-08-22: FastAPI 0.141.1,
  SQLAlchemy 2.0.52, Alembic 1.19.1, pydantic-settings 2.15.0, Psycopg 3.3.4,
  pytest 9.1.1, pytest-asyncio 1.4.0, Testcontainers 4.15.0, HTTPX 0.28.1, Ruff 0.16.4,
  ty 0.0.73, detect-secrets 1.5.0, prek 0.4.14, and uv-build 0.12.5. Native external
  verifier pins are actionlint 1.7.12 and zizmor 1.29.0.
- Functions stay under 100 lines and complexity 8; lines stay within 100 characters.
- The container build belongs to issue #5 and is not part of this plan.
- Existing records guardrails remain independent and green.

## File map

- `pyproject.toml`, `uv.lock`: package metadata, exact direct pins, tool configuration.
- `src/bunson/config.py`: runtime settings and cached loader.
- `src/bunson/database.py`: declarative metadata and async engine factory.
- `src/bunson/workers.py`: inert lifecycle-owned supervisor seam.
- `src/bunson/app.py`: application factory, lifespan, health endpoint.
- `alembic.ini`, `alembic/env.py`, `alembic/script.py.mako`, `alembic/versions/.gitkeep`:
  migration environment tied to runtime settings and metadata.
- `tests/conftest.py`: isolated Postgres URL and engine fixtures.
- `tests/test_config.py`, `tests/test_database.py`, `tests/test_app.py`: behavior tests.
- `tests/test_repository_contract.py`: gate, pin, workflow, and hook contracts.
- `tests/test_lock_portability.py`: marker, wheel-tag, metadata, and failure behavior.
- `scripts/check_lock_portability.py`: fail-closed ppc64le wheel audit from ADR 0027.
- `justfile`: sole definitions of verification commands.
- `.pre-commit-config.yaml`: prek local hook invoking only `just verify`.
- `.github/workflows/verify.yml`: pinned setup and Postgres service invoking only the recipe.
- `README.md`: exact prerequisites and fresh-clone verification path.

## Task 1: Freeze package and repository contracts

Interfaces: `pyproject.toml` defines package `bunson`, Python floor, groups, and tool options;
`uv.lock` supplies every later command. `just verify` is consumed verbatim by CI and prek.

1. Add `tests/test_repository_contract.py` tests that parse repository files and assert the
   required verification arms, exact one-line `just verify` consumers, Psycopg binary pin,
   and absence of `asyncpg` and `uvloop`. Assert locked Python verifiers are invoked through
   `uv run`, while exact native actionlint and zizmor prerequisites remain outside the lock.
   Add `tests/test_lock_portability.py` with fixed lock-package and artifact metadata
   fixtures covering Python 3.11/3.13 marker divergence, ppc64le and universal wheels,
   incompatible-only wheels, sdists, absent and malformed metadata, fetch failure, and the
   empty exemption map. Every negative case must assert a nonzero result.
2. Run `uvx --from pytest==9.1.1 pytest -q tests/test_repository_contract.py
   tests/test_lock_portability.py`; expect missing-manifest assertions and an import failure
   for the portability module. This bootstrap supplies only the test runner.
3. Add `pyproject.toml` with the exact Global Constraints pins and configure Ruff, ty,
   pytest, and uv-build. Run `uv lock`; expect a newly generated lock with no resolution
   error. Inspect lock package names for forbidden dependencies.
4. Add `justfile`, `.pre-commit-config.yaml`, `.github/workflows/verify.yml`,
   `scripts/check_lock_portability.py`, and README setup. Keep marker and wheel evaluation
   pure and inject the PyPI fetch boundary so the fixed tests never use the network. Use a
   Python 3.11/3.13 CI matrix;
   install pinned uv, just, actionlint, and zizmor outside the lock, with the latter two
   built from their native sources. The script must read `uv.lock`, fetch PyPI artifact
   metadata fail-closed, evaluate active markers separately for CPython 3.11 and 3.13 on
   linux/ppc64le, accept compatible platform wheels or `py3-none-any`, and have an empty
   exemption mapping.
   Every active package in the lock, including development groups, must be audited.
5. Run `uv run pytest -q tests/test_repository_contract.py tests/test_lock_portability.py`;
   expect all contract and fail-closed portability cases to pass.
6. Run the portability script and each non-test verification arm; expect exit 0. Commit as
   `build: establish repository verification contract`.

Acceptance: exact direct pins resolve; CI and prek contain no duplicated verification
command; the lock excludes forbidden packages and passes the ppc64le audit.

## Task 2: Implement settings and database wiring

Interfaces: `Settings.database_url: str`; `load_settings() -> Settings`;
`Base: DeclarativeBase`; `create_database_engine(database_url: str) -> AsyncEngine`.
Alembic consumes `Base.metadata` and `load_settings().database_url`.

1. Add settings tests for the local default, `BUNSON_DATABASE_URL`, cache isolation, and
   rejection of a URL whose driver is not `postgresql+psycopg`.
2. Add database tests proving wrong-driver rejection before allocation.
3. Run `uv run pytest -q tests/test_config.py tests/test_database.py`; expect import failure.
4. Implement `config.py` and `database.py` with the exact interfaces above and no import-time
   connection. Add the Alembic environment using those interfaces.
5. Run the focused tests; expect all non-Postgres tests to pass.
6. Commit as `feat: add runtime and database foundations`.

Acceptance: configuration is environment-driven and cached; only the async Psycopg dialect
is accepted; Alembic and runtime code share metadata and settings.

## Task 3: Prove real Postgres and application lifespan behavior

Interfaces: `postgres_url() -> Iterator[str]` and `postgres_engine(postgres_url) ->
AsyncIterator[AsyncEngine]` fixtures; `WorkerSupervisor.start() -> None` and `.stop() ->
None` async methods; `create_app(supervisor: WorkerSupervisor | None = None) -> FastAPI`.

1. Extend `tests/test_database.py` with `SELECT 1` against a `postgres_engine` fixture.
2. Run the database test; expect pytest's missing-fixture error because `postgres_engine`
   does not exist yet. Add `tests/conftest.py` using `TEST_DATABASE_URL` or
   `PostgresContainer('postgres:17-alpine')`, translating the URL to
   `postgresql+psycopg` and disposing the engine in `finally`. Re-run and expect `SELECT 1`
   to return 1.
3. Add application tests with a recording supervisor proving start-before-health and
   stop-after-normal-exit. Use a partially started failing supervisor to prove `stop()` is
   called, the app never serves, and its startup exception remains primary even when cleanup
   also fails. Assert `GET /healthz` returns `{"status": "ok"}`.
4. Run `uv run pytest -q tests/test_app.py`; expect import failure.
5. Implement the inert supervisor and application factory. Run the focused app tests; expect
   all to pass.
6. Run `just verify`; expect every arm and the complete test suite to pass. Commit as
   `feat: add application lifespan and Postgres fixture`.

Acceptance: the app owns the future worker lifecycle; health is database-independent; a real
Psycopg async connection is tested and always disposed.

## Task 4: Verify the complete fresh-checkout path

Interfaces: no new interfaces; this task proves Tasks 1–3 as one installation.

1. Run `uv sync --frozen --python 3.11` and `uv run --python 3.11 pytest -q`; expect no
   lock changes and a passing floor-version suite. Repeat with Python 3.13 and expect the
   same result.
2. Run `uv run prek install` and `uv run prek run --all-files`; expect the locked prek and
   local `just verify` hook to pass. The repository contract must assert these invocations.
3. Run `just verify`; expect Ruff, ty, detect-secrets, actionlint, zizmor, portability audit,
   and pytest all to exit 0.
4. Ensure `.agent/` is ignored. Run steps 4–7 inside one Bash process. Allocate one temporary
   root under `.agent/`, define `cleanup()` to move that root to the desktop trash with
   `gio trash`, and immediately register `trap cleanup EXIT`. Pass its `records` child to
   `./.github/scripts/check-records-test.sh`; expect exit 0.
5. Run `BASE_SHA=$(git merge-base HEAD origin/main) RECORD_PROFILES=adr
   ./.github/scripts/check-records.sh`; expect exit 0.
6. Confirm `git status --porcelain` contains only intended tracked changes, then commit any
   verification-only corrections with a conventional commit.
7. Record `git rev-parse HEAD`, create separate `py311` and `py313` clones under the trapped
   temporary root using `git clone --no-local`, and check out that exact SHA in each. In the
   first clone run `uv sync --frozen --python 3.11` and `just verify`; in the second run the
   same commands with Python 3.13. Expect exit 0 and `git status --porcelain` empty in each.
   Record the tested SHA, run `trap - EXIT`, then call `cleanup` exactly once. Earlier exits
   retain the registered trap, so the entire temporary root is recoverably disposed on
   success and failure.

Acceptance: the documented setup works from the committed lock; every local and existing
record gate passes without warnings; no generated or untracked artifact remains.
