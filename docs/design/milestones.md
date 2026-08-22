# Milestones to MVP

Each milestone ends in a demo-able state and lands on `main` with green CI.
Milestone boundaries are also where the settled decisions (D1–D9 and the ADR record
set) get exercised end-to-end.

**Schedule.** The original plan was 16 weeks and predated the substrate decisions in
`docs/adr/` — zones, addressing, secrets, runner isolation, the API contract, data
lifecycle. With those included the plan is **21 weeks with the cuts listed at the
bottom, or 26 weeks without them**. Both numbers are here on purpose: the trade should
be visible now rather than rediscovered in week 14.

## M-1 — Design change set (~1 week, no code)

The five documentation pull requests that record these decisions. Listed as a
milestone because it is the item most likely to be skipped and the most expensive to
skip: two of the fixes correct instructions that cannot work as written, and
implementing them as originally written would produce code that has to be torn out.

## M0 — Skeleton, identity & substrate (weeks 1–3)

- Repo scaffold: FastAPI app, SQLAlchemy 2 + Alembic, Postgres, config
  (pydantic-settings), container build.
- Guardrails mirroring hmc-mcp's: a `justfile` whose `just verify` runs lint, type
  check, secret scan, workflow audit and tests, invoked identically by CI and by
  pre-commit hooks. The records gate is already installed.
- OIDC authn (code+PKCE, client-credentials, device flow), JIT user/group
  provisioning, local break-glass admin.
- Core schema: User/Group, AuditLog, Site, Zone, Backend, Secret,
  CredentialVerifier.
- API substrate that is expensive to retrofit: `/api/v1` prefix, UUIDv7 ids,
  `Idempotency-Key` middleware (ADRs 0019–0021).
- `SecretStore` with encrypted columns (ADR 0014).
- hmc-mcp pinned by tag (needs hmc-mcp#382), the unsupported-surface manifest, and
  the CI test that fails on any import of a symbol whose body calls `asyncio.run()`
  (ADR 0001).
- `FakeProvider` skeleton and the provider contract-suite harness (ADR 0006).
- REST: `/whoami`, `/auth/token`, `/users`, `/groups`, `/zones`.
- Exit: an agent (client-credentials) and a human (device flow) both authenticate and
  appear as principals with audit entries; the import guard demonstrably fails on a
  deliberately added bad import.

## M1 — Inventory: zones, manual & HMC reconciliation (weeks 3–6)

- Inventory schema: Cec, PciAdapter, SriovPort, LogicalSystem, StoragePool, Disk,
  InventoryEvent, provenance rules (D6).
- **HmcProvider.reconcile** over `hmc_mcp.api`: CECs, LPARs, CPU/MEM capacity, SR-IOV
  adapters/ports, VIOS storage.
- Ownership detection: stamp-or-UUID-correlation, re-stamp on interrupted stamp, bulk
  per-CEC description reads (ADR 0002). Which transport serves the description is
  `HmcProvider`'s choice and is settled by this milestone's own first run against a
  real HMC; hmc-mcp#374 tracks the library's internal disagreement about it, and
  #375 an upstream bulk read Bunson does not wait for.
- HMC session strategy: one session per reconciler pass, per-backend semaphore,
  `verify_ssl=True`, explicit config construction (ADR 0004).
- x86 static registration endpoint + IPMI reachability heartbeat.
- REST: `/systems` (read + manual-field patch), `/backends`, admin sync trigger;
  reconciler on interval.
- Exit: real HMC lab visible in `/systems` with capacity and SR-IOV data; manual x86
  boxes listed; drift events recorded; an LPAR whose stamp write was interrupted is
  recovered rather than orphaned.

## M2 — Reservations & power (weeks 6–8)

- AccessPolicy/Rule, SystemPool, loans, Reservation; effective-policy engine including
  the zone gate (ADR 0010).
- Command queue + executor; HmcProvider.power; ipmitool power for x86. IPMI
  credentials become the first real `SecretStore` consumer.
- Bunson-side ownership check before every unguarded HMC mutation, `power_lpar`
  included (architecture.md).
- Release actions (power_off/leave_on), watchdog reservation expiry.
- CLI: `bunson system list/reserve/release/power`, `--json` mode.
- Exit: reserve an existing LPAR and an x86 machine via CLI as an agent principal;
  power cycle both; audit trail complete; a principal without zone permission is
  refused despite holding a pool grant.

## M3 — Dynamic provisioning: NIM path (weeks 8–13) — *the critical deliverable*

- Upstream prerequisites: async install and job polling (hmc-mcp#366, #364), async
  DLPAR (#365), and a supported re-stamp operation (#376).
- SystemSpec validation with `schema_version` and the up-converter (ADR 0025);
  Request model; Image registry (NIM variant).
- `IpamProvider` seam with **`pool` mode only**; `AddressAllocation` leasing, and the
  **`gc` worker** carrying the address orphan sweep (ADRs 0007–0008). The worker
  arrives here rather than in M7 because the sweep it performs is what stops a
  crashed provisioning job from leaking an address; retention classes are added to
  it in M7.
- Scheduler: candidate computation including zone and address predicates, placement,
  reverse-match ([scheduling.md](scheduling.md)); per-principal quotas; blocker
  reports.
- Addressing-mode × install-method matrix (ADR 0009).
- `NimProvider`: preflight, client definition, resource allocation, deallocation
  (ADR 0011).
- Provisioner state machine: create LPAR → address → networking → storage → install
  via the async job composition → RMC/SSH verify → `ready`; deprovision pipeline;
  per-request lifecycle policy (D3) with persistent-LPAR return-to-pool (mandatory
  reprovision on re-match — credential-clean handover lands in M4 with the agent).
- Verification predicates on every step, and the verify-before-re-drive sweep
  (ADR 0024).
- MCP server v1 (inventory/reserve/request tools) + coverage test harness.
- Exit: `bunson request create` for a spec'd LPAR → system created on the CEC,
  NIM-installed, SSH-reachable, released → deleted (ephemeral) or pooled (persistent).
  A killed worker mid-provision resumes without creating a second LPAR.

Five weeks rather than three: this milestone absorbs most of the new substrate because
most of it is load-bearing for provisioning.

## M4 — Install method B, NetBox, PCIe/SR-IOV (weeks 13–16)

- NetBox `IpamProvider` against the M3 seam, including the cached-availability rule.
- Persistent-pool handover reuse: agent-credential rotation, handover-token exchange,
  watchdog idle-window revocation (scheduling.md).
- ISO + cloud-init pipeline: upload_iso with digest verification (ADR 0016), seed
  generation, bunson-agent v1 (enroll, install-complete callback, protocol version —
  ADR 0018), boot-order management.
- Spec coverage for SR-IOV logical ports, dedicated PCIe slots, NPIV vFC adapters;
  multi-NIC placement. **Depends on hmc-mcp#217**, live-hardware proof of PCIe
  assignment, which has mocked coverage only today.
- Failure handling per provisioning.md (deadlines, undo, debug windows).
- Exit: same request flow over ISO install; SR-IOV-port-bearing LPARs created and
  released cleanly.

## M5 — Jobs, tmt harness, results, runners (weeks 16–18)

- Job/RecipeSet/Recipe, tmt plan pointers, `RunnerHost`/`RunnerLease`, slot leasing and
  the `queued-for-runner` state (ADRs 0012–0013), roles/multihost.
- Watchdog recipe deadlines, Result tree, log streaming and serving by opaque
  `log_id` (ADR 0022).
- REST + CLI + MCP for job submit/watch/results; JUnit-style export.
- Exit: a two-host RecipeSet (client+server roles) runs tmt plans from git against
  provisioned systems; results queryable via API/CLI/MCP; a test asserts the runner
  container has no route to HMC, IPMI or Postgres.

## M6 — x86 IPMI + PXE provisioning (weeks 18–20)

- X86Provider: TFTP root management, grub/pxelinux config keyed per known MAC,
  kickstart/preseed/autoinstall rendering, ipmitool boot/power, agent callback.
- `external-dhcp` addressing mode — this is where it is actually needed — and the
  shared-segment coexistence guard (ADR 0017).
- Image registry PXE variant with digest verification; x86 Request flow through the
  same scheduler.
- Exit: x86 request provisions a bare-metal box end-to-end through the identical API
  surface used for LPARs (backend modularity proven, D7).

## M7 — Hardening & MVP cut (weeks 20–21)

- Retention classes added to the M3 `gc` worker (ADR 0023); crash-recovery sweeps;
  retry/backoff
  tuning; quota enforcement tests; agent-parity matrix (human vs agent outcome
  equality); structured logging, correlation ids, the metric set and the blocker
  endpoint (ADR 0026); deployment docs; scheduler query performance pass.
- Exit criteria = MVP definition:
  1. Inventory of CECs/LPARs/x86 auto-synced, provenance-clean, across zones.
  2. Reserve/loan/policy workflows via REST+CLI+MCP, agents = humans.
  3. Dynamic ppc64le provisioning (NIM + ISO) incl. SR-IOV/PCIe specs.
  4. Dynamic x86 provisioning (IPMI+PXE).
  5. Jobs with tmt + results, on isolated runner hosts.
  6. One-command deploy; recovery from worker crash mid-provision; **restore from
     backup with an in-flight provisioning job present, without duplicate creation or
     wrongful deletion**.

## Cuts taken to hold 21 weeks

In the order they would be reversed if time allowed:

1. **`on-system` tmt mode** → post-MVP. Removes a trust-boundary variant; runner mode
   is the default anyway.
2. **OpenTelemetry tracing** → post-MVP. Structured logs, correlation ids, metrics and
   the blocker endpoint answer the support question; tracing is the optimisation.
3. **Object-storage log backend** → post-MVP, made a non-event by ADR 0022.
4. **Console capture** → not a cut so much as an acknowledgement; there is nothing
   upstream to build on (ADR 0003).

**NetBox mode is the designated relief valve.** If M4 comes under pressure, ship the
seam and `pool` mode and add the NetBox provider after MVP — the seam is the
irreversible decision, the provider is additive.

Dropping multi-host RecipeSets would save about a week and is the last resort; it
weakens the tmt story materially and is not recommended.

## Post-MVP (tracked, not scheduled)

Web UI; preemption & priorities; cross-zone RecipeSet placement; console/vterm
capture; NIM master resource management; SAN zoning; firmware orchestration;
geo-distributed control plane; OTel tracing; object-storage logs; on-system tmt mode;
additional backends (libvirt/KVM).
