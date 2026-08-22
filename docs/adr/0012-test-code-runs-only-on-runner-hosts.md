# 0012 — Execute test code only on registered runner hosts

## Status

Accepted (2026-08-22)

## Context

Runner mode was specified as "the scheduler launches tmt in a container on the runner
host", and nothing in the design said what the runner host was. It appeared nowhere in
the data model, the topology, or the deployment requirements.

What runner mode actually does is fetch a tmt plan from an arbitrary git repository
named in a Recipe and execute it, holding SSH keys to the reserved systems under test.
That is untrusted code by construction — a user submits the repository reference, and
the system runs whatever it contains.

The undefined "runner host" would default in practice to the machine already running
the workers: the bunson-api host. That host holds HMC credentials, IPMI credentials,
NetBox and NIM credentials, the secret-store key, and the database connection. Running
arbitrary test code there puts every credential in the lab one container escape away
from a user-supplied git repository.

## Decision

Test code executes only on **registered runner hosts** — `RunnerHost`, a first-class
resource with an `fqdn`, the zones it can reach, a concurrency cap, and a state. A
runner host has SSH reach to reserved systems and HTTPS reach to bunson-api, and
deliberately no route to the HMC, IPMI networks, or Postgres.

The boundary is the host, not the container. Container isolation on the runner is
defence in depth; it is not what is being relied on.

`on-system` mode — the agent running tmt locally on the reserved system — remains
available as a **per-pool opt-in** with its consequence stated: test code then runs
alongside the agent's system-bound credential. That is acceptable because the
credential is worthless on any other system and the tenant already has root, but it is
a pool owner's decision rather than a default.

This is written as an invariant in the non-goals, not as an MVP scope note. It does
not relax later.

## Consequences

Deployment gains a requirement: at least one runner host per zone whose recipes use
runner mode. That is real operational cost, and it is the cost of the boundary.

Runners become an exhaustible, schedulable resource, which is why ADR 0013 exists.
Runner reachability enters candidate computation and runner capacity enters dispatch.

A zone with no runner host cannot run runner-mode recipes at all, and says so with a
blocker report rather than falling back to somewhere more convenient. The absence of a
fallback is the point: a fallback would be the control-plane host.

## Considered & rejected

- **Run tmt containers on the bunson-api host.** judgment: simplest to deploy and the
  reason the ambiguity existed. It places arbitrary user-supplied code on the host
  holding every credential in the lab, and relies on container isolation as a security
  boundary against an adversary who chose the code. The cost of a breach is the entire
  lab; the cost of the alternative is a machine.
- **Rely on container hardening instead of host separation** (rootless, seccomp, user
  namespaces). judgment: worth doing anyway, and not sufficient alone. Container
  escapes are a live class of vulnerability, and the asset behind this one is the
  credential set for all lab hardware. Defence in depth, not the boundary.
- **Make `on-system` the only mode and drop runner mode.** judgment: removes the
  boundary question entirely and was seriously considered. Rejected because tests that
  need an external vantage point — watching a system reboot, testing from off-host,
  driving a system that is deliberately broken — cannot run on the system under test.
- **Defer runner hosts to post-MVP and use the control-plane host meanwhile.**
  judgment: "temporarily put the untrusted code next to the credentials" is how it
  becomes permanent, and the data model would have to change afterwards anyway.
