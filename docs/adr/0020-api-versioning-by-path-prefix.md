# 0020 — Version the API by path prefix with an additive-only rule

## Status

Accepted (2026-08-22)

## Context

The design declared "the REST API is the product", generated the OpenAPI schema as its
contract, derived MCP tool schemas from it, and generated clients from it — and said
nothing about what happens when the contract changes.

The consumers make this sharper than usual. A generated Python client is redeployed
when someone upgrades it. MCP tool schemas are consumed by agents that may be running
against a cached description. And CI pipelines pin whatever worked. There is no
mechanism here for telling any of them that a field changed meaning.

"v1" appeared once, as a label on a table of resources, with no statement of what
membership in v1 guaranteed.

## Decision

Version by path prefix: `/api/v1`.

**Within a version, changes are additive only.** New endpoints, new optional request
fields, new response fields and new enum members are permitted. Removing or renaming a
field, making an optional field required, tightening validation, narrowing an enum, or
changing a field's meaning are not — those require a new version.

Retiring a version means shipping the next one alongside it, marking the old with
`Deprecation` and `Sunset` headers, and honouring a stated support window.

Generated clients and MCP tool schemas pin a version. The agent-parity matrix runs per
version, so a human and an agent are guaranteed identical outcomes on each supported
version rather than only on the newest.

## Consequences

Clients gain a contract they can rely on and a machine-readable warning when it is
ending. `Deprecation`/`Sunset` are standard headers, so this needs no bespoke
signalling.

Running two versions concurrently during a window means the permission engine, the
scheduler and the audit trail are shared while the surfaces differ — which is
manageable precisely because the design already forbids business logic in request
handlers. Handlers translate; workers execute; only the translation is duplicated.

New enum members are permitted additively, which means clients must tolerate unknown
enum values. That is a real obligation on client authors and it belongs in the client
generation guidance, because a client that switches exhaustively on an enum will break
on a change this policy calls compatible.

The additive-only rule will occasionally force a v2 for a change that feels small. That
is the rule working — "small" is a judgement made by the person changing it, not by the
person whose pipeline breaks.

## Considered & rejected

- **Header-based versioning** (`Accept: application/vnd.bunson.v1+json`). judgment:
  more RESTful in the purist sense, and worse in practice for this audience — it is
  invisible in a URL, awkward in `curl`, easy to omit, and the failure mode of omitting
  it is silently getting a different version.
- **No versioning; never break the contract.** judgment: this is the current state, and
  it is a promise the project cannot keep. Every breaking change would then arrive
  unannounced.
- **Date-based versions** (`/api/2026-08-22`). judgment: works well for large public
  APIs with many concurrent versions; for a single-lab internal service it multiplies
  versions without adding information.
- **Version each resource independently.** judgment: finer-grained and it means a
  client must track N versions instead of one, and the OpenAPI document no longer
  describes a coherent surface.
