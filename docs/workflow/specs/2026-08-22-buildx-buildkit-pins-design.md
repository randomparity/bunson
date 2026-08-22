# Buildx and BuildKit Pinning Design

## Scope

Issue #18 requires the verification workflow to select fixed Buildx and BuildKit
versions. The change is limited to `.github/workflows/verify.yml`, its focused repository
contract test, and these workflow records. The existing QEMU image and container build
behavior remain unchanged.

## Design

The existing `docker/setup-buildx-action` step will use its supported `version` input to
select Buildx `v0.36.1`. It will use `driver-opts` to select
`moby/buildkit:v0.32.2@sha256:28a898719c18a33f4e8000685287fa36fd0dd9560c6440227d3a732d79bb41d8`.
The tag is a readable annotation; the digest is the immutable identity.

Docker's v0.36.1 Buildx release declares its BuildKit dependency update to v0.32.2, so
the pair is release-aligned. Docker's registry manifest for the chosen BuildKit digest
contains Linux manifests for amd64, arm64, and ppc64le, covering the repository's declared
target architectures.

The repository-contract test will extract the bounded setup-buildx step and require its
exact action pin, `version`, and BuildKit tag-plus-digest. This association prevents inert
comments or unrelated YAML fields from satisfying the contract. The test will also preserve
the existing QEMU assertion. Exact-value assertions make a version or digest change an
explicit, reviewed repository-contract update.

## Alternatives

- Keep action defaults: rejected because both tool selections remain mutable.
- Pin only version tags: rejected because registry tags can be repointed.
- Pin unrelated QEMU configuration in the same edit: rejected as outside issue #18.

## Threat model

The existing GitHub Actions job crosses a supply-chain boundary when it downloads Buildx
and starts a privileged BuildKit daemon image. Repository maintainers and Docker release
publishers are trusted; registry tag mutation and an unreviewed upstream default change are
not. Exact workflow pins control both boundary crossings, and the contract test prevents
their silent removal. This design adds no permissions, secrets, network endpoints, or input
parsing. Compromise of the reviewed upstream release itself is outside this issue.

## Acceptance criteria

- The workflow selects Buildx `v0.36.1` through `version`.
- The workflow selects the multi-architecture BuildKit v0.32.2 index by immutable digest
  through `driver-opts`, retaining the readable tag.
- A focused repository-contract test fails if either pin is removed or changed.
- Existing QEMU configuration and container build commands/assertions are unchanged, and
  the existing container verifications continue to pass.
- `just verify` passes.

## Workflow facts

- Branch: `feat/pin-buildx-buildkit-18`
- Base branch: `main`
- Guardrail: `just verify`
- Host: x86_64; targets: amd64, arm64, ppc64le; relationship: included
