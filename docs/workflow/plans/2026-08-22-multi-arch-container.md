# Multi-architecture container implementation plan

## Goal and architecture

Build Bunson's production environment for `linux/amd64` and `linux/ppc64le` while statically
enforcing ADR 0027's wheel-only ppc64le dependency contract. Uv declares and locks both supported
Linux environments; a fail-closed Python audit evaluates the active runtime graph; BuildKit installs
the frozen production environment for each target without executing tests under emulation.

Tech stack: Python 3.11, uv 0.12.x lock format, `packaging` wheel/marker APIs, Docker BuildKit,
buildx, QEMU, Just, and GitHub Actions.

## Global constraints

- Supported targets are exactly `linux/amd64` and `linux/ppc64le`.
- The audited interpreter is CPython 3.11 on Linux ppc64le.
- A selected runtime registry package passes only with a compatible ppc64le wheel or
  `py3-none-any`; missing or malformed artifacts and unlisted source builds fail closed.
- ADR 0027's exemption list is empty. Any future entry must name package, version constraint,
  accountable reviewer, and ISO expiry date or milestone.
- Alembic and its Mako/MarkupSafe graph are migration tooling, installed in the default development
  environment but excluded from production dependencies and images.
- Pin minimal `uvicorn==0.52.4` as the production ASGI server; do not install `uvicorn[standard]`
  because ADR 0027 forbids the uvloop dependency that extra may select.
- Ppc64le test execution remains deferred to M7. This issue builds but never runs the suite under
  emulation.
- Do not touch models, migrations, or schema tests owned by issue #6.
- Actions are pinned by full SHA; CI keeps `contents: read` and does not push an image.

## File map

- `pyproject.toml`, `uv.lock`: declare and resolve both supported environments; add pinned minimal
  Uvicorn as the runtime server and `packaging` as
  a direct pinned development dependency used by the audit; move Alembic into a default-installed
  `migration` dependency group that production excludes.
- `scripts/audit_ppc64le_lock.py`: select the ppc64le runtime graph and validate locked wheels and
  the explicit exemption schema.
- `tests/test_ppc64le_lock_audit.py`: focused behavioral tests for graph, wheel, and exemption
  outcomes.
- `Containerfile`: frozen two-stage production installation.
- `scripts/verify-container.sh`: prerequisite checks and sequential target builds.
- `tests/test_repository_contract.py`: repository-level container, recipe, target, and CI wiring.
- `justfile`: expose lock and container verification recipes; include the audit in `verify`.
- `.github/workflows/verify.yml`: configure QEMU/buildx before the aggregate verification recipe.

## Task 1: Lockfile portability audit

Interfaces:

- Consumes `pyproject.toml`, `uv.lock`, and ADR 0027's empty exemption decision.
- Provides `scripts/audit_ppc64le_lock.py [project-root]`, exit 0 on a portable selected runtime
  graph and nonzero with package-specific stderr otherwise.
- Later tasks call it through `just audit-ppc64le-lock`.

Steps:

1. Add tests that invoke the audit on temporary minimal projects. Include ppc64le-tagged and
   `py3-none-any` success, inactive-marker exclusion, malformed wheel, no-wheel/source-only,
   non-registry dependency, malformed exemption, and expired exemption cases. Run
   `uv run pytest -q tests/test_ppc64le_lock_audit.py`; expect failure because the script is absent.
2. Implement TOML validation, normalized-name graph traversal, `packaging.markers.Marker`
   evaluation, and `packaging.utils.parse_wheel_filename` compatibility checks. Keep exemption
   parsing strict and the in-source list empty. Run the focused test; expect all cases to pass.
3. Add the exact two Linux environment markers, `uvicorn==0.52.4` as a runtime dependency, and the
   pinned direct development dependency in `pyproject.toml`. Move Alembic from
   `project.dependencies` to a named `migration` group and set
   uv's default groups to `dev` and `migration`; production installation later uses
   `--no-default-groups`. Run `uv lock`; expect `uv.lock` to change and `uv lock --check` to pass.
4. Run `uv run python scripts/audit_ppc64le_lock.py`; expect a portable-package count and exit 0.
5. Commit with `feat: audit ppc64le lock compatibility` after focused tests and `just verify` pass.

Acceptance: only active runtime packages are audited; standard compatible tags and
`py3-none-any` pass; malformed/missing/unlisted source artifacts fail; exemptions cannot be
invented outside the enumerated constant.

Rollback: revert the task commit; no external or persistent state is created.

## Task 2: Reproducible target image builds

Interfaces:

- Consumes the frozen `uv.lock`, project metadata, and application package.
- Provides `Containerfile` and `scripts/verify-container.sh`, whose no-argument invocation builds
  both literal target platforms locally without pushing or running tests.
- The aggregate `just verify` recipe and CI call this interface.

Steps:

1. Extend repository-contract tests to require a Python 3.11 multi-stage Containerfile, frozen
   production-only uv sync using `--no-default-groups`, literal target list in the verifier, no
   test command in the build path, and a `verify-container` Just recipe invoked by `verify`. Run
   the focused contract test; expect failure on absent files and recipe.
2. Add a Containerfile that copies locked metadata before source, performs
   `uv sync --frozen --no-default-groups --no-install-project`, repeats
   `--no-default-groups` when installing the project, and runs the application as a non-root user.
   Set the runtime command to Uvicorn's `--factory` mode for `bunson.app:create_app` and bind on all
   container interfaces. Add a Bash verifier with `set -euo pipefail`,
   actionable Docker/buildx prerequisite errors, and sequential `--platform`/`--load` builds for
   amd64 and ppc64le. Add `audit-ppc64le-lock` and `verify-container` recipes; include both in the
   existing `verify` recipe.
3. Run the focused repository contract test; expect pass. Run `shellcheck` and `shfmt -d` on the
   verifier; expect no findings.
4. Run `just verify-container`; expect both target builds to succeed through the configured local
   buildx/QEMU environment and no tests to execute inside either image.
5. Commit with `feat: build portable control-plane images` after `just verify` passes.

Acceptance: both images install from the frozen lock, no image is pushed, the script fails clearly
when its prerequisites are absent, and ppc64le execution is limited to package installation/build.

Rollback: images are local disposable build outputs; reverting removes the build entry points.

## Task 3: CI multi-architecture gate

Interfaces:

- Consumes `just verify-container`, the Containerfile, and the static audit.
- Provides QEMU/buildx setup in each existing verification matrix arm before the repository's
  aggregate recipe runs.

Steps:

1. Extend repository-contract tests to require immutable setup action SHAs,
   `persist-credentials: false`, QEMU/buildx setup before the exact `just verify` invocation. Run the
   focused test; expect failure before workflow edits.
2. Add docker/setup-qemu-action v4.2.0 at
   `96fe6ef7f33517b61c61be40b68a1882f3264fb8` and docker/setup-buildx-action v4.2.0 at
   `bb05f3f5519dd87d3ba754cc423b652a5edd6d2c`, resolved from their immutable release tags on
   2026-08-22. Keep the existing `just verify` call. Do not add registry login, package
   permissions, or test execution.
3. Run the focused contract test, `actionlint`, and `zizmor .github/workflows/`; expect all pass.
4. Run `just verify`, the records regression suite in a fresh temporary directory, and the ADR
   records gate against `origin/main`; expect all checks green and a clean tracked worktree.
5. Commit with `ci: verify multi-architecture container builds`.

Acceptance: PR CI builds both platforms without publishing, existing Python checks remain intact,
and workflow/security linters report no findings.

Rollback: reverting removes the CI job without affecting application or persisted data.
