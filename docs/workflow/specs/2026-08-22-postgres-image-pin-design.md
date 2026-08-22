# PostgreSQL Test Image Pinning Design

## Scope

Issue #15 requires CI and local integration tests to select the same immutable PostgreSQL
17 Alpine image while retaining the readable tag. The database configuration and behavior,
application dependencies, and the Buildx/BuildKit pins from PR #19 remain unchanged.

The selected reference is
`postgres:17-alpine@sha256:18cfe3ef5e6815560c98237d6216d1e5119702fb0f3894c8785dd58b8bbe5d73`.
On 2026-08-22, `docker buildx imagetools inspect postgres:17-alpine` resolved that digest as
an OCI image index for PostgreSQL 17.11 on Alpine 3.24. Its platform manifests include both
`linux/amd64` and `linux/ppc64le`, the repository's declared target architectures.

## Design

Both existing consumers will embed the exact tag-plus-digest reference. GitHub Actions will
use it as the Postgres service image, and `PostgresContainer` will receive it unchanged. No
new configuration entry point or shared runtime constant is warranted for two declarative
consumers in different formats.

The repository-contract test will isolate the `postgres` service mapping under the workflow's
`services` block, require exactly one `image` scalar there, and parse `tests/conftest.py` with
Python's AST to require exactly one active `PostgresContainer` call with one literal image
argument. It will require both extracted values to be identical and to equal the expected
tag-plus-64-hex digest. Rejecting missing, duplicate, dynamic, or ambiguous active consumers
prevents comments, dead helpers, and unrelated YAML fields from satisfying the contract. Existing
assertions continue to protect the Buildx/BuildKit pins.

Focused tests will exercise the extractors with source snippets, not only the current checkout.
They cover the passing exact reference plus missing and duplicate workflow image scalars, missing
and duplicate fixture calls, a non-literal fixture argument, cross-consumer inequality, and a
reference without a valid 64-hex digest. Each promised rejection therefore has a test that
triggers it.

## File map

- `.github/workflows/verify.yml` owns the CI Postgres service image reference.
- `tests/conftest.py` owns the local Testcontainers image reference.
- `tests/test_repository_contract.py` owns active-consumer extraction, equality, digest-shape,
  and negative drift assertions.
- `docs/workflow/specs/2026-08-22-postgres-image-pin-design.md` records this design.
- `docs/workflow/plans/2026-08-22-postgres-image-pin.md` records the executable TDD sequence and
  resume context.

## Error handling and rollback

An unavailable or invalid digest fails at the existing container-pull boundary with the
underlying Docker/Testcontainers diagnostic. The contract test fails earlier for repository
drift. Rollback is a normal revert; updating PostgreSQL later requires reviewing a new index
digest and changing both consumers plus the expected contract value in one commit.

## Threat model

- Boundary inventory: existing CI and local test runners pull an image selected by repository
  text from Docker Hub. The change adds no boundary and narrows the existing mutable-tag
  boundary to a content-addressed index.
- Actor model: Docker Hub and the Docker Official Images publication process are trusted to
  serve the bytes named by the reviewed digest. A compromised mutable tag can no longer change
  selected content without a repository edit. Repository contributors remain able to propose
  pin updates through normal review.
- Controls: the OCI digest provides content identity; the readable tag preserves operator
  context; the contract test requires exact cross-consumer equality and digest shape; existing
  CI executes the pinned service image.
- Out of scope: image provenance signatures and vulnerability scanning are not introduced by
  issue #15. Registry availability and revocation remain external service risks.

## Alternatives

- Digest-only references were rejected because they hide the selected PostgreSQL release line
  from maintainers and violate the readable-tag criterion.
- Pinning one platform manifest was rejected because CI runs on amd64 while Bunson also declares
  ppc64le support; the reviewed OCI index preserves platform selection.
- A new Python constant or generated configuration file was rejected because YAML cannot consume
  a Python constant directly, so it would add generation machinery for only two occurrences.

## Acceptance criteria

- CI and Testcontainers use the exact same reviewed tag-plus-index-digest reference.
- The selected index contains Linux amd64 and ppc64le manifests.
- A focused repository-contract test resolves exactly one active workflow service image and one
  active AST call, then fails if either changes independently, becomes ambiguous, or loses the
  immutable digest.
- Focused snippet cases prove every missing, duplicate, non-literal, unequal, and malformed-digest
  rejection path.
- Database settings and the Buildx/BuildKit pins remain byte-for-byte unchanged.

## Resume context

- Branch: `feat/pin-postgres-digest-15`
- Base branch: `main`
- Guardrails: `just verify`; records suite/gate as exercised by the repository checks
- Host: x86_64; targets: x86_64 and ppc64le; relationship: included
