# Multi-architecture container and lock audit design

## Scope

Issue #5 implements ADR 0027's existing portability decision. Bunson must produce an image for
`linux/amd64` and `linux/ppc64le`, and every runtime dependency selected for CPython 3.11 on
Linux ppc64le must have a compatible ppc64le wheel or a `py3-none-any` wheel. The change does not
execute tests under ppc64le emulation; M7 owns that proof. Models, migrations, and schema tests
remain owned by issue #6.

The repository stays dependency-locked with uv. The minimal pure-Python Uvicorn distribution is
pinned as the production ASGI server; its `standard` extra is deliberately excluded because it
would add uvloop, which ADR 0027 forbids. Alembic moves from production dependencies into a
named `migration` dependency group that is installed in the default development environment but
excluded from the production image. This keeps Mako and MarkupSafe outside the audited runtime
graph without weakening ADR 0027 or inventing an exemption. The design creates
no new architecture decision: [ADR 0027](../../adr/0027-arch-portable-control-plane.md) already
settles the supported architectures, wheel rule, empty exemption set, and deferred test execution.

## Architecture

Three checks form one portability contract:

1. `pyproject.toml` declares the two supported Linux resolution environments and the `migration`
   dependency group. The default development environment includes both `dev` and `migration`,
   while production explicitly installs no dependency groups. `uv.lock` is regenerated from that
   declaration and is the audit's only package-artifact input.
2. `scripts/audit_ppc64le_lock.py` walks the locked runtime dependency graph for CPython 3.11 on
   Linux ppc64le. It evaluates lock dependency markers, ignores inactive and development-only
   packages, and checks each selected registry package's locked wheels with standard wheel-tag
   parsing. A compatible manylinux ppc64le wheel or `py3-none-any` passes. Missing or malformed
   wheel data, source-only packages, non-registry runtime packages, and expired or malformed
   exemptions fail with a package-specific diagnostic. The exemption table is an explicit empty
   constant traced to ADR 0027; changing it requires all four enumerated fields: normalized package
   name, version constraint, reviewer, and ISO expiry date or milestone.
3. `Containerfile` installs the frozen production environment in a two-stage Python 3.11 image
   and starts `bunson.app:create_app` through minimal Uvicorn as an unprivileged user.
   A dedicated script invokes BuildKit for both target platforms with `--load` one platform at a
   time, because a multi-platform result cannot be loaded into the local image store. The build
   installs dependencies under the target architecture and never runs the test suite.

`just verify` runs the static lock audit and the two-platform container build with the existing
code-quality and test checks. The build remains an addressable `just verify-container` sub-recipe
because it requires a Docker daemon, prior QEMU registration, and buildx; the recipe validates
those prerequisites but never configures privileged host state. CI configures QEMU/buildx before
invoking the same aggregate `just verify` contract.

## Components and data flow

- `pyproject.toml` supplies uv's supported-environment markers and separates migration tooling
  from production runtime dependencies.
- `uv.lock` records artifacts and dependency markers for both environments.
- `scripts/audit_ppc64le_lock.py` loads both TOML files, validates the exact ppc64le declaration,
  traverses from the local `bunson` package, and reports all incompatible selected packages in one
  run. It has no network access and does not infer exemptions from prose.
- `scripts/verify-container.sh` validates that Docker and buildx are usable, then builds amd64 and
  ppc64le sequentially from `Containerfile`. CI registers QEMU and creates a buildx builder before
  calling it.
- `.github/workflows/verify.yml` configures QEMU/buildx in the existing verification job before
  the aggregate recipe. SHA-pinned Docker actions build without pushing.

## Failure behavior

Every checker fails closed. The lock audit identifies the package, version, and reason (no
compatible wheel, malformed URL/filename, unsupported source, bad exemption, or absent target
declaration). The container verifier names a missing Docker/buildx prerequisite before building;
BuildKit errors remain visible unchanged. CI does not publish images or request package-write
permission.

The audit uses normalized distribution names and parses wheel filenames instead of substring
matching. Marker evaluation fixes `python_version=3.11`, `sys_platform=linux`,
`platform_machine=ppc64le`, and the corresponding implementation fields. Wheels must match the
CPython 3.11 Linux ppc64le compatible-tag set or be exactly pure Python (`py3-none-any`).

## Security and trust boundaries

The lockfile and project configuration are repository-controlled inputs parsed as TOML; malformed
structures stop the audit and are never evaluated as code. Wheel URLs are reduced to their final
filename and parsed by `packaging`, so package metadata cannot construct a command or filesystem
destination. Docker receives only literal platform names and the repository root as build context.
CI uses read-only contents permission, immutable action SHAs, no registry credentials, and
`push: false` behavior.

Untrusted pull-request authors can change the lock, Containerfile, scripts, and workflow. The
controls are reviewable source, the fail-closed audit, action pinning, BuildKit's isolated build
context, and no secret or write-token exposure. Base-image and package-registry compromise are
outside this issue; existing digest-update and dependency-review processes own supply-chain
freshness. Runtime ppc64le correctness is explicitly outside scope until M7.

## Testing

Focused tests build synthetic lock documents and prove graph selection, marker filtering,
ppc64le-tagged acceptance, `py3-none-any` acceptance, malformed artifact rejection, unlisted
source-build rejection, and strict exemption schema/expiry behavior. Repository-contract tests
prove both targets are declared, `just verify` invokes the audit and container recipe, CI invokes
the aggregate recipe after QEMU/buildx setup,
the workflow actions are immutable, and the Containerfile uses frozen production installation.
The repository contract also proves Alembic is present in the `migration` group, absent from
`project.dependencies`, installed by default for development, and excluded from the image.

The tests first fail against the missing audit and build contract. After implementation,
`just verify` must pass. On this x86_64 host, `just verify-container` exercises both builds through
QEMU but does not run the suite inside either image. The independent records guardrail remains
green and no ADR index update is needed.

## Alternatives

- Query PyPI during every audit. Rejected because the lockfile is the reviewed artifact and a live
  registry query makes verification non-reproducible and vulnerable to metadata drift.
- Treat every package in `uv.lock` as active. Rejected because uv records development and
  platform-conditional packages; that would flag Windows-only artifacts that cannot enter the
  ppc64le runtime image.
- Infer compatibility from URL substrings. Rejected because wheel compatibility is a standardized
  tag calculation and substring matching mishandles compressed platform tags and malformed names.
- Run ppc64le tests in the container job. Rejected by ADR 0027, which assigns emulated execution to
  M7 while retaining the affordable target-architecture installation build in M0.

## Durable workflow context

- Branch: `feat/multi-arch-container-5`
- Base branch: `main`
- Guardrail: `just verify`
- Container proof: `just verify-container`
- Records regression: `./.github/scripts/check-records-test.sh <fresh-temp-dir>/records`
- ADR records gate: `BASE_SHA=origin/main RECORD_PROFILES=adr ./.github/scripts/check-records.sh`
