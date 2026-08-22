# 0027 — Keep the control plane portable across x86_64 and ppc64le

## Status

Accepted (2026-08-22)

## Context

Bunson manages both Power and x86 systems, but the design did not constrain the
architecture of the host running `bunson-api` and Postgres. M0 will establish the
dependency lock and container build, so portability has to be settled before those
artifacts encode an accidental x86_64-only choice.

The dependency class most likely to break portability is a package that resolves on
x86_64 but has neither a ppc64le wheel nor a pure-Python wheel. At the versions checked
for this decision, `asyncpg` and `uvloop` are in that class. Psycopg 3's binary
distribution supports ppc64le.

The same boundary affects how CI treats source builds, how Bunson temporarily consumes
the untagged hmc-mcp repository, and what architecture-specific validation can honestly
be promised during M0.

## Decision

The Bunson control plane supports both x86_64 and ppc64le. Dependency resolution and the
container build must preserve both targets. The ordinary resolver and x86_64 image build
validate x86_64; the additional lockfile audit below detects packages that would otherwise
resolve on x86_64 while failing on ppc64le.

Use **Psycopg 3 with its binary distribution** (`psycopg[binary]`, supplied by the
`psycopg-binary` package), through SQLAlchemy 2's asyncio support, as the PostgreSQL
driver. Do not depend on `asyncpg`. Do not install or enable `uvloop`. The lock chooses
a compatible Psycopg 3 release; at decision time, `psycopg-binary` 3.3.4 supplies
ppc64le wheels for its supported CPython versions.

The ppc64le lockfile audit accepts a package only when every active dependency marker
resolves to a wheel compatible with the declared Python ABI and `linux/ppc64le`, using
standard wheel-tag semantics; a compatible `py3-none-any` wheel also passes. Missing or
malformed artifact data and source distributions fail closed unless an exact enumerated
source-build exemption applies. The exemption list is currently **empty**. An unlisted
source build fails the audit. Any future entry must name the package and version
constraint, the reviewer accountable for accepting the build risk, and an expiry date or
milestone; an expired entry fails the audit until it is removed or replaced by a newly
reviewed entry.

hmc-mcp is pinned by tag if a tag exists when its M0 pinning work begins. If no tag
exists, issue #7 pins it temporarily by full commit SHA and protects the pin with the
facade-signature test required by the architecture design. This decision replaces ADR
0001's rejection of a SHA pin only for that bounded contingency. Creation of the `v0.1.0`
git tag in randomparity/hmc-mcp expires every earlier initial pin, whether a SHA or a
pre-`v0.1.0` tag: issue #7 must then re-pin Bunson to `v0.1.0` and remove the SHA
contingency when present.

Ppc64le image compatibility remains an M0 requirement. Executing the test suite on
ppc64le is deferred to M7; until then, architecture-specific runtime behaviour is not
claimed as tested.

Agent credential issuance is deferred to M4 and must not assume that the deployment's
IdP creates one OAuth client per agent. M0 may use Keycloak client credentials, but that
mechanism is not the portable agent-identity contract.

## Consequences

The dependency lock and container build have a falsifiable portability rule: a missing
wheel cannot be waved through by an unnamed free-form exception. Adding an exception is
an explicit, time-bounded review decision.

Psycopg 3 becomes part of the M0 stack and later database code must use its SQLAlchemy
async dialect. Removing uvloop avoids another architecture-dependent installation path.

The portability rule makes dependency and installation compatibility testable without
claiming runtime correctness on Power. That residual remains visible until M7 begins
executing the suite on ppc64le.

The temporary hmc-mcp SHA pin cannot become a permanent silent exception. Its facade
test bounds the compatibility risk while the upstream release is unavailable, and the
`v0.1.0` event ends the exception.

M4 owns an explicit identity-design boundary instead of inheriting Keycloak's convenient
per-agent client model as an accidental requirement.

## Considered & rejected

- **Use asyncpg.** verified: `curl -s https://pypi.org/pypi/asyncpg/json` for
  asyncpg 0.31.0 on 2026-08-22 reported no ppc64le-tagged or `py3-none-any`
  wheel, so it would require an unapproved source build on one supported target.
- **Use Psycopg 3 without selecting a portable distribution.** verified:
  `curl -s https://pypi.org/pypi/psycopg-binary/json` for `psycopg-binary` 3.3.4
  on 2026-08-22 reported ten ppc64le wheels; naming `psycopg[binary]` preserves the
  distribution whose artifacts were checked.
- **Enable uvloop where it installs.** verified:
  `curl -s https://pypi.org/pypi/uvloop/json` for uvloop 0.22.1 on 2026-08-22
  reported no ppc64le-tagged or `py3-none-any` wheel. A target-dependent event-loop
  policy adds operational variance without being required by the control-plane design.
- **Allow free-form source-build exceptions.** judgment: an audit whose operator can
  exempt any failure without an enumerated, accountable, expiring entry does not enforce
  portability.
- **Require all ppc64le tests in M0.** judgment: emulated execution imposes a large
  recurring cost while the per-PR image build covers the dependency-resolution failure
  that motivated this decision. M7 already owns hardening and scheduled validation.
- **Wait for an hmc-mcp release before pinning it.** judgment: M0 work should not be
  blocked on an undated upstream tag when a full SHA plus the facade-signature test gives
  a bounded contingency with a concrete expiry.
- **Make one IdP client per agent the identity contract.** judgment: that binds Bunson's
  agent model to a provisioning feature that corporate IdPs commonly restrict. M4 is the
  milestone that owns agent enrollment and can settle a provider-independent boundary.
