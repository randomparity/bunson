# Pin Buildx and BuildKit

Goal: make the verification builder toolchain reproducible while preserving its behavior.
The setup-buildx action remains the sole builder setup entry point and receives exact client
and daemon pins. A repository-contract test owns pin drift detection.

Tech stack: GitHub Actions YAML and pytest.

## Global constraints

- Buildx is `v0.36.1`.
- BuildKit is `moby/buildkit:v0.32.2@sha256:28a898719c18a33f4e8000685287fa36fd0dd9560c6440227d3a732d79bb41d8`.
- Existing QEMU configuration and container build commands/assertions remain unchanged;
  existing container verifications continue to pass.
- Base branch is `main`; the guardrail is `just verify`.

## Task 1: Enforce and configure the pins

Files: modify `tests/test_repository_contract.py` and `.github/workflows/verify.yml`.

Interfaces: the test consumes the workflow's existing setup-buildx action line and its YAML
`with` mapping. CI relies on that step to create the builder used by `just verify-container`.

1. Extend `test_native_verifier_versions_and_ci_matrix_are_explicit` to extract the bounded
   setup-buildx step and require its exact `version: v0.36.1` line and exact
   `image=moby/buildkit:v0.32.2@sha256:28a898719c18a33f4e8000685287fa36fd0dd9560c6440227d3a732d79bb41d8`
   driver option while retaining its QEMU assertion.
2. Run `uv run pytest -q tests/test_repository_contract.py` and expect failure because the
   workflow has neither input.
3. Add a `with` mapping to the setup-buildx step containing `version: v0.36.1` and a YAML
   block scalar `driver-opts` whose only line is the exact BuildKit tag-plus-digest.
4. Run `uv run pytest -q tests/test_repository_contract.py` and expect all tests to pass.
5. Run `just verify` and expect every repository guardrail, including actionlint, zizmor,
   pytest, and multi-architecture container verification, to pass with zero warnings.
6. Review `git diff main...HEAD` and confirm no QEMU configuration or container build
   command/assertion changed, then commit with a Conventional Commit subject no longer
   than 72 characters.

Acceptance: both pins are exact and readable, the regression test bites before the workflow
edit and passes afterward, and the full guardrail is green. Rollback is a single commit revert.
