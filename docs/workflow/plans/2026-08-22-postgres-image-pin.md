# Pin the PostgreSQL test image

## Goal and architecture

Replace both mutable PostgreSQL test-image references with one reviewed immutable OCI index
reference. Keep the two existing consumers declarative and make their equality an executable
repository contract. The implementation uses GitHub Actions YAML, Python pytest source inspection,
and the existing Testcontainers fixture.

## Global constraints

- Use `postgres:17-alpine@sha256:18cfe3ef5e6815560c98237d6216d1e5119702fb0f3894c8785dd58b8bbe5d73`.
- Preserve database configuration and behavior.
- Preserve the Buildx version and BuildKit image pins from PR #19 byte-for-byte.
- Support the declared x86_64 and ppc64le targets through the multi-architecture image index.
- Add no dependency, generated configuration, schema, migration, or application API.

## File map

- `tests/test_repository_contract.py`: defines and checks the cross-consumer pin contract.
- `.github/workflows/verify.yml`: selects the pinned CI service image.
- `tests/conftest.py`: selects the same pinned Testcontainers image.
- `docs/workflow/specs/2026-08-22-postgres-image-pin-design.md`: durable design record.
- `docs/workflow/plans/2026-08-22-postgres-image-pin.md`: implementation and resume record.

## Task 1: Prove and implement the shared immutable reference

Interfaces:

- Consumes the existing `services.postgres.image` YAML scalar and
  `PostgresContainer(<image>)` call.
- Produces exact textual equality between those image values and the expected tag-plus-digest.
- Existing database environment variables, health checks, ports, and Buildx step are unchanged.

Steps:

1. Replace the mutable-tag assertion in `tests/test_repository_contract.py` with a test that reads
   `.github/workflows/verify.yml`, isolates the `postgres` service block and its single `image`
   scalar, parses `tests/conftest.py` with `ast.parse`, requires exactly one
   `PostgresContainer` call with one string-literal argument, and asserts equality with the exact
   reference from Global constraints. Add focused snippet tests for a passing exact reference,
   missing/duplicate workflow images, missing/duplicate/non-literal fixture calls, unequal
   consumers, and an absent or malformed digest. Run
   `uv run pytest -q tests/test_repository_contract.py`; expect the focused test to fail because
   both consumers still contain the mutable tag, proving the test bites.
2. Change only the service image scalar in `.github/workflows/verify.yml` and the string argument to
   `PostgresContainer` in `tests/conftest.py` to the exact reference. Re-run
   `uv run pytest -q tests/test_repository_contract.py`; expect all tests to pass.
3. Re-read the workflow's setup-buildx block and database settings against `origin/main` to confirm
   neither changed. Run `git diff --check`; expect exit 0 with no output.
4. Run `just verify`; expect every lint, type, secret, workflow, pytest, and container-build check to
   exit 0 with zero warnings. Run `git status --porcelain` and require only intended tracked files.
5. Commit the tested implementation with a Conventional Commits subject no longer than 72
   characters. Rollback is `git revert` of that commit.

Acceptance criteria:

- Both consumers contain the exact same tag-plus-digest reference.
- The contract test fails on independent consumer drift or digest removal.
- Existing database behavior and builder pins are unchanged.
- Focused and aggregate guardrails pass.
