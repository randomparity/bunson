# Bunson Design Specification

Bunson is a hosted lab system tracker, reservation system, and provisioning
server. It covers the operational core of Beaker (inventory, reservations,
scheduling, provisioning, power control, job/test execution with results) and
adds what Beaker never had: **dynamic system provisioning** — users describe
the hardware they need and Bunson creates it (today: LPARs on PowerVM CECs),
not just hands out statically existing machines.

## Document map

| Document | Contents |
|---|---|
| [overview.md](overview.md) | Goals, non-goals, terminology, settled decisions |
| [architecture.md](architecture.md) | Components, stack, BackendProvider abstraction |
| [data-model.md](data-model.md) | Inventory, requests, jobs, reservations, results |
| [scheduling.md](scheduling.md) | Matching requests to capacity, placement |
| [provisioning.md](provisioning.md) | Provisioning pipelines (PowerVM/HMC, NIM, ISO, x86 IPMI+PXE), power, deprovisioning |
| [api-and-agents.md](api-and-agents.md) | REST API principles, authn/z, human/agent parity, CLI & MCP |
| [networking.md](networking.md) | Zones, addressing modes, IPAM providers, DNS, boot networks, coexistence |
| [security.md](security.md) | Trust boundaries, secrets at rest, runner isolation, artifact integrity |
| [operations.md](operations.md) | Deployment, dependency management, data lifecycle, recovery, observability |
| [milestones.md](milestones.md) | Milestone plan to the first release |
| [../adr/](../adr/) | Architecture Decision Records — every decision settled after D9, with its rationale and rejected alternatives |

## One-paragraph architecture

Single FastAPI + Postgres monolith with in-process asyncio workers (inventory
reconciler, scheduler, provisioner, command executor) serving many **zones** —
the unit of network and hardware heterogeneity, which may span sites and which
owns its own addressing mode and IPAM provider. Hardware-specific work
is isolated behind a `BackendProvider` interface with three implementations,
one of which is an in-repo simulator so the protocol is designed against more
than the hardware that happens to exist; the first real provider wraps
`hmc_mcp.api` for PowerVM (ppc64le), a second covers x86 via IPMI + PXE.
Everything mutates through one REST API; the CLI and MCP server are thin
clients of it, and agents hold the same principals and permissions as human
users. Web UI is post-MVP.
