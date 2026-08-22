# Milestones to MVP

Each milestone ends in a demo-able state and lands on `main` with green CI.
Milestone boundaries are also the points where the settled decisions (D1–D9)
get exercised end-to-end.

## M0 — Skeleton & identity (week ~1–2)

- Repo scaffold: FastAPI app, SQLAlchemy 2 + Alembic, Postgres, config
  (pydantic-settings), CI (lint, type-check, tests), container build.
- OIDC authn (code+PKCE, client-credentials, device flow), JIT user/group
  provisioning, local break-glass admin.
- Core schema: User/Group, AuditLog, Site, Backend.
- REST: `/whoami`, `/auth/token`, `/users`, `/groups`.
- Exit: an agent (client-credentials) and a human (device flow) both
  authenticate and appear as principals with audit entries.

## M1 — Inventory: manual + HMC reconciliation (weeks ~2–4)

- Inventory schema: Cec, PciAdapter, SriovPort, LogicalSystem, StoragePool,
  Disk, InventoryEvent, provenance rules (D6).
- **HmcProvider.reconcile** over `hmc_mcp.api`: CECs, LPARs (with ownership
  token detection → foreign vs bunson-owned), CPU/MEM capacity, SR-IOV
  adapters/ports, VIOS storage.
- x86 static registration endpoint + IPMI reachability heartbeat.
- REST: `/systems` (read + manual-field patch), `/backends`, admin sync
  trigger; reconciler on interval.
- Exit: real HMC lab visible in `/systems` with capacity and SR-IOV data;
  manual x86 boxes listed; drift events recorded.

## M2 — Reservations & power (weeks ~4–6)

- AccessPolicy/Rule, SystemPool, loans, Reservation; effective-policy engine.
- Command queue + executor; HmcProvider.power; ipmitool power for x86.
- Release actions (power_off/leave_on), watchdog reservation expiry.
- CLI: `bunson system list/reserve/release/power`, `--json` mode.
- Exit: reserve an existing LPAR and an x86 machine via CLI as an agent
  principal; power cycle both; audit trail complete.

## M3 — Dynamic provisioning: NIM path (weeks ~6–9) — *the critical deliverable*

- SystemSpec validation, Request model, Image registry (NIM variant).
- Scheduler: candidate computation + placement + reverse-match
  ([scheduling.md](scheduling.md)); per-principal quotas.
- Provisioner state machine: create LPAR → networking (virt_eth/SR-IOV per spec) → storage → `hmc_install_lpar_os`
  → RMC/SSH verify → `ready`; deprovision pipeline; per-request lifecycle
  policy (D3) with persistent-LPAR return-to-pool (mandatory reprovision on
  re-match — credential-clean handover reuse lands in M4 with the agent)
  + DLPAR reshape reuse.
- MCP server v1 (inventory/reserve/request tools) + coverage test harness.
- Exit: `bunson request create` for a spec'd LPAR → system created on the
  CEC, NIM-installed, SSH-reachable, released → deleted (ephemeral) or
  pooled (persistent).

## M4 — Install method B + PCIe/SR-IOV specs (weeks ~9–11)

- Persistent-pool handover reuse: agent-credential rotation, handover-token
  exchange, watchdog idle-window revocation (scheduling.md, Reservation
  handover).
- ISO + cloud-init pipeline: upload_iso, seed generation, bunson-agent v1
  (enroll, install-complete callback), boot-order management.
- Spec coverage for SR-IOV logical ports (VLAN), dedicated PCIe slots,
  NPIV vFC adapters; multi-NIC placement.
- Failure handling per provisioning.md (deadlines, undo, debug windows).
- Exit: same request flow over ISO install; SR-IOV-port-bearing LPARs
  created and released cleanly.

## M5 — Jobs, tmt harness, results (weeks ~11–13)

- Job/RecipeSet/Recipe, tmt plan pointers, runner mode (containerized tmt
  with `--connect`), on-system mode via bunson-agent, roles/multihost.
- Watchdog recipe deadlines, Result tree, log streaming/serving.
- REST + CLI + MCP for job submit/watch/results; JUnit-style export.
- Exit: a two-host RecipeSet (client+server roles) runs tmt plans from git
  against provisioned systems; results queryable via API/CLI/MCP.

## M6 — x86 IPMI + PXE provisioning (weeks ~13–15)

- X86Provider: TFTP root management, grub/pxelinux config, kickstart/preseed/
  autoinstall rendering, ipmitool boot/power, agent callback completion.
- Image registry PXE variant; x86 Request flow through the same scheduler.
- Exit: x86 request provisions a bare-metal box end-to-end through the
  identical API surface used for LPARs (backend modularity proven, D7).

## M7 — Hardening & MVP cut (weeks ~15–16)

- Crash-recovery sweeps, retry/backoff tuning, quota enforcement tests,
  agent-parity matrix test (human vs agent outcome equality), audit review
  tooling, deployment docs (HMC creds, TFTP root, NIM prerequisites),
  performance pass on scheduler queries.
- Exit criteria = MVP definition:
  1. Inventory of CECs/LPARs/x86 auto-synced, provenance-clean.
  2. Reserve/loan/policy workflows via REST+CLI+MCP, agents = humans.
  3. Dynamic ppc64le provisioning (NIM + ISO) incl. SR-IOV/PCIe specs.
  4. Dynamic x86 provisioning (IPMI+PXE).
  5. Jobs with tmt + results.
  6. One-command deploy; recovery from worker crash mid-provision.

## Post-MVP (tracked, not scheduled)

Web UI; preemption & priorities; NIM master management; SAN zoning; firmware
orchestration; multi-site scheduling; additional backends (libvirt/KVM).
