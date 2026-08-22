# 0018 — Version the agent protocol and declare a minimum supported version

## Status

Accepted (2026-08-22)

## Context

bunson-agent is delivered by baking it into install media: a NIM `script`
customization resource, a cloud-init seed package, a kickstart stanza. Once installed
it stays. On persistent pooled systems (D3) it can survive many reservations and many
server releases without ever being reinstalled.

So the deployed fleet is permanently of mixed vintage, talking to a server that keeps
moving. The agent's surface is not small — enrollment, heartbeat, install-complete
callback, log streaming, results, and the handover-token exchange — and every one of
those is a place a change breaks an old agent.

Nothing in the design mentioned versioning, a minimum supported version, or an upgrade
path. The default outcome is that the first breaking change silently strands every
pooled system: the agent keeps running, its calls start failing, and the symptom
surfaces as unexplained recipe failures on particular machines.

## Decision

The agent carries a protocol version, declares it at enrollment and on every
heartbeat, and the server declares a minimum supported version. `LogicalSystem`
records `agent_version`, `agent_protocol_version` and `agent_last_seen`, so the fleet's
version spread is a query rather than an investigation.

An agent below the minimum is **refused and its system routed to reprovisioning**,
rather than left running and failing. Handover and reprovision are the upgrade points,
which is a natural fit: handover already re-fetches per-reservation credentials and
seed data, so an agent replacement rides along on a transition that is already
happening.

## Consequences

Compatibility becomes a decision with a stated window rather than an accident. The
minimum-supported version is a lever an operator can reason about, and the fleet's
spread is visible before a change is made rather than after.

Raising the minimum forcibly reprovisions every pooled system below it, which is
disruptive by design — it is the alternative to those systems failing mysteriously.
The blast radius of raising it is queryable in advance, which is most of the point.

Reprovision-on-old-agent means a system can be reclaimed from a pool for reasons
unrelated to its hardware, which the pooling logic has to expect.

## Considered & rejected

- **Keep the agent API permanently backward compatible.** judgment: the honest version
  of this is "never change the agent API", which no protocol survives. The dishonest
  version is discovering the break in production.
- **Upgrade agents in place from the server.** judgment: a remote-code-update channel
  into every reserved system in the lab is a large new attack surface, and it would run
  against systems a tenant currently holds and may have modified. Reprovisioning is
  slower and has no such surface.
- **Version the REST endpoints and let old agents keep using old versions.** judgment:
  the API versioning policy covers human and MCP clients, which are re-deployable. An
  agent baked into install media is not, so supporting it that way means keeping every
  historical endpoint alive indefinitely with no event that ever retires one.
- **Detect incompatibility by letting calls fail and inferring from the errors.**
  judgment: this is the do-nothing option's failure mode, described as if it were a
  design. The symptom appears far from the cause.
