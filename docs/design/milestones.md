# Milestones to first release

This plan replaces the M-1 to M7 plan of 2026-08-22. The GitHub milestones of the same
names are the working record; this document explains the order.

Each milestone ends in a demo-able state and lands on `main` with green CI.

## Why the plan was redrawn (2026-12-10)

A review of the design against its dependencies found four things the earlier plan did
not account for.

- **The HMC library changed underneath the design.** It is now `hmcpctl`. Its stable
  surface is six connection names, its ownership stamp grammar is `[hmcpctl owner:…]`,
  and most of the gaps the design planned to work around are closed upstream. ADRs 0001,
  0002 and 0003 describe a library that no longer exists.
- **The NIM install path cannot work as designed.** The HMC install job it was built on
  does not exist. The ppc64le install path is now a per-target launcher ISO built by
  iso-chain-loader, which covers Linux only.
- **Some zones are not reachable from the control plane.** A zone-local executor is a
  requirement, not a later option.
- **Risk was back-loaded.** The first real install was scheduled for weeks 8 to 13, after
  the provider contract had been frozen against a simulator.

Other design documents and ADRs still use the old M0 to M7 names and still describe the
old library and the NIM path. Milestone 1 corrects them. Until it lands, this table maps
the names:

| Old milestone | Now |
|---|---|
| M-1 Design change set | done |
| M0 Skeleton, identity and substrate | done in part; the rest is milestones 3 and 4 |
| M1 Inventory | 5 |
| M2 Reservations and power | 6 |
| M3 Dynamic provisioning, NIM path | 2 (tracer) and 7; NIM dropped |
| M4 Install method B, NetBox, PCIe/SR-IOV | ISO path folded into 7; the rest is Later |
| M5 Jobs, tmt, runners | Later |
| M6 x86 IPMI + PXE | Later |
| M7 Hardening and MVP cut | 8 |

## First-release scope

ppc64le Linux only: HMC inventory, reservations, and dynamic LPAR provisioning from a
request to an SSH-reachable system, through REST and the CLI, across isolated zones.

Out of the first release, each a later milestone: jobs and tmt, x86 provisioning, NetBox,
SR-IOV and dedicated PCIe, the MCP server, AIX, and the guest agent with credential-clean
handover.

## 1 — Design refresh (docs only)

Bring the design set in line with the dependencies as they are, before more code is
written against it.

- Supersede ADR 0001: consume `hmcpctl.operations.*` primitives pinned to a tag, guarded
  by a per-symbol signature check.
- Supersede ADR 0002: the `[hmcpctl owner:bunson …]` stamp, `caller_token` for the job
  id, required stamping, and the REST bulk ownership read.
- Supersede ADR 0003: console capture and reference-code polling exist upstream.
- Supersede ADR 0011 and amend ADR 0009: iso-chain-loader is the only ppc64le install
  method in the first release; the install-method seam stays shaped for AIX.
- New ADRs: the zone executor and its protocol; a step-oriented provider contract (do,
  verify, undo, resumable); capacity claims; failure classes; state and enum policy;
  schema conventions.
- Rewrite issues #7 and #8 and re-scope epic #2.
- Exit: no design document or open issue names `hmc_mcp`, the HMC `InstallLPAR` job, or
  NIM as a first-release path.

## 2 — Tracer bullet on real hardware

One thin path through every risky seam against a real HMC, before any contract is frozen.
Static token authentication, no scheduler, no policy engine.

- A zone executor that claims work from the control plane over outbound HTTP and runs
  provider steps in its zone.
- Provisioning as persisted steps: create and stamp the LPAR, assign a static address,
  build and publish launcher media, upload and mount it, boot, observe the boot-started
  reference code, reach the system over SSH, decommission.
- One `hmcpctl` client per flow and a per-backend bound on concurrent sessions.
- Depends on iso-chain-loader #97 (unattended RHEL harness) and #80 (reinstall onto an
  existing disk), and on an `hmcpctl` tag carrying the operations used.
- Exit: ten consecutive create, install, SSH-ready, delete cycles on a real CEC. A
  `kill -9` during each step resumes without a second LPAR, a leaked address or a leaked
  ISO. An HMC outage mid-job fails the job without marking the system broken. Step
  timings and surprises are recorded as ADR amendments.

## 3 — Identity and API substrate

The rest of the original M0. It needs no hardware, so it runs alongside milestone 2.

- `SecretStore` and install-time seeding (#9).
- `/api/v1`, UUIDv7 identifiers, `Idempotency-Key`, correlation ids (#10).
- OIDC authentication, JIT provisioning, the break-glass admin (#11).
- Identity and zone read surfaces (#12).
- Executor enrolment and credentials, and where backend credentials live for an isolated
  zone.
- Exit: an agent and a human both authenticate and appear as principals with audit
  entries. An executor enrols, authenticates, and is refused after revocation.

## 4 — Provider contract, queue and schema hardening

Freeze the contracts using what milestone 2 learned, and stress them without hardware.

- The `BackendProvider` step contract, `FakeProvider`, and the contract suite (#8).
- The `hmcpctl` pin, import manifest and signature check (#7).
- Command queue: zone-keyed claims, leases, attempt counts, a persisted quiescent time,
  serialization per system and per backend, and a failure class on every result.
- A capacity claim ledger, so in-flight jobs hold CEC capacity and addresses.
- Schema conventions: named constraints, text with CHECK constraints instead of database
  enums, status-history tables, and the audit row shape.
- Exit: the contract suite passes for `FakeProvider` under injected capacity races, stuck
  installs, foreign mutation, backend outage and executor crash. Two executors contending
  for one zone never run a command twice. Concurrent placements cannot over-commit a
  simulated CEC.

## 5 — Inventory and reconciliation

- Inventory schema: CEC, LogicalSystem, adapters, storage pools, InventoryEvent,
  provenance rules (D6).
- `HmcProvider.reconcile` running in the zone executor; ownership classification by stamp
  or job correlation.
- REST: `/systems`, `/backends`, an admin sync trigger.
- Exit: a real HMC lab in an isolated zone is visible in `/systems` with capacity data.
  Drift events are recorded. An LPAR with an interrupted stamp is recovered. A
  foreign-owned LPAR is tracked and never mutated.

## 6 — Reservations, policy and power

- AccessPolicy, pools, loans, Reservation; the effective-policy engine with the zone gate
  (ADR 0010).
- Power through the command queue, with an ownership check and verification of effect.
- Release actions and reservation expiry.
- CLI: `bunson system list/reserve/release/power`, with `--json`.
- Exit: reserve and power-cycle an existing LPAR through the CLI as an agent principal,
  with a complete audit trail. A principal with a pool grant and no zone permission is
  refused. A failed release action quarantines the system instead of returning it to the
  pool.

## 7 — Dynamic provisioning

The critical deliverable, built on contracts proven in milestones 2 and 4.

- SystemSpec and Request; the image registry with the iso-chain method.
- Scheduler: candidates, placement with capacity claims, blocker reports, quotas.
- `pool`-mode IPAM with leased allocations (ADRs 0007 and 0008).
- The provisioner and the deprovision pipeline; ephemeral and persistent lifecycles, with
  reprovision on reuse.
- The `gc` worker: orphaned addresses and published launcher ISOs.
- Exit: `bunson request create` for a spec'd LPAR produces an SSH-reachable system, and
  release deletes it or returns it to the pool. A killed executor or control plane
  mid-provision resumes without creating a second LPAR. A request that cannot be
  satisfied reports the failing predicate.

## 8 — Hardening and first release

- Crash-recovery and restore-from-backup drills with a provisioning job in flight.
- Structured logs, the metric set, the blocker endpoint (ADR 0026).
- Deployment documentation for the control plane and zone executors; test execution on
  ppc64le (ADR 0027).
- A scheduler benchmark at synthetic scale.
- Exit, which is the first-release definition:
  1. Inventory auto-synced across isolated zones.
  2. Reserve, loan and policy workflows through REST and the CLI, with agents equal to
     humans.
  3. Dynamic ppc64le Linux provisioning through launcher media.
  4. Restore from backup with a provisioning job in flight, without duplicate creation or
     wrongful deletion.

## Later (tracked, not scheduled)

Each becomes its own milestone when picked up.

- Jobs, the tmt harness, results and runner hosts (ADRs 0012, 0013 and 0022).
- x86 IPMI and PXE provisioning (D7, ADR 0017).
- The NetBox IPAM provider and `external-dhcp` mode.
- SR-IOV logical ports, dedicated PCIe slots, NPIV.
- The MCP server (D8).
- An AIX install method.
- The guest agent and credential-clean handover of pooled systems (ADR 0018).
- Web UI, preemption, cross-zone RecipeSets, firmware orchestration.
