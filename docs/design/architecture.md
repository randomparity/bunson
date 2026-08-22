# Architecture

## Topology

```
                OIDC IdP
                   │ tokens (humans: code+PKCE, agents: client-credentials)
    CLI ───────────┤
    MCP server ────┤──►  bunson-api (FastAPI, single process)
    curl/CI ───────┘          │
                              │ SQLAlchemy 2 (Psycopg 3)
                        Postgres  ── SecretStore (AES-GCM columns,
                              ▲        operator-supplied key)
                              │
              in-process asyncio workers (lifespan-managed):
               reconciler · scheduler · provisioner · executor · watchdog · gc
                              │
                              ├──►  runner hosts (registered, per-zone)
                              │      tmt containers ── SSH ──► reserved systems
                              │      no route to HMC / IPMI / Postgres
                              │
              BackendProvider (protocol)
               ├── HmcProvider      → hmc_mcp.api → HMC REST (+SSH fallback)
               ├── X86Provider      → ipmitool / SSH + TFTP+HTTP boot assets
               └── FakeProvider     → in-repo simulator; no hardware, CI default

              IpamProvider (protocol, one per zone)
               ├── NetBoxIpam       → NetBox REST
               ├── PoolIpam         → Bunson-held AddressPool
               └── DhcpIpam         → observe-only

              NimProvider           → SSH to the NIM master (per-install
                                      client definition, resource allocation)
```

One deployable process. Workers are asyncio tasks started in the app lifespan.
One control plane and one Postgres serve many **zones**, which may span sites
([networking.md](networking.md)); backends, networks, IPAM providers and runner
hosts are all per-zone, because the control plane cannot assume it reaches every
zone the same way. The worker loop boundaries (all state in Postgres, no
in-memory scheduling truth) keep a future service-split open without designing
for it now.

## Components

### bunson-api (FastAPI)

REST API per [api-and-agents.md](api-and-agents.md). Owns authn/z, validation,
permission checks, audit trail, OpenAPI schema (source for MCP tool coverage).
No business logic that workers need is allowed to live only in request
handlers: handlers enqueue work; workers execute.

### Workers

All poll Postgres queues with `SELECT ... FOR UPDATE SKIP LOCKED` semantics;
every long-running operation is a row (`command`, `provisioning_job`) so
crash-recovery is "re-read the table".

| Worker | Responsibility |
|---|---|
| **reconciler** | Per-backend inventory sync. HMC: pull CECs, LPARs, CPU/MEM capacity, SR-IOV adapters/ports, VIOS storage; diff into inventory tables (see D6). x86: verify heartbeat/IPMI reachability of statically registered machines |
| **scheduler** | Match pending requests/recipes against available capacity ([scheduling.md](scheduling.md)); on match, create `provisioning_job`s |
| **provisioner** | Drive `BackendProvider.provision/install/deprovision` state machines ([provisioning.md](provisioning.md)) |
| **executor** | Run the async command queue: power actions, boot config, tmt launches; per-system serialization and quiescent periods (pattern taken from Beaker's beaker-provision). Leases runner slots before dispatching a runner-mode recipe |
| **watchdog** | Expiry of reservations, recipe timeouts, stuck-install detection, runner-queue maximum wait, agent-credential idle-window revocation |
| **gc** | Reclamation: orphaned address leases whose job died without compensating ([networking.md](networking.md)), plus retention sweeps once retention classes are defined. Nothing else in the system owns deletion |

### BackendProvider protocol

The seam for hardware families. Async interface, one instance per registered
backend (a backend = one HMC, or one PXE-controlled network segment):

```python
class BackendProvider(Protocol):
    async def reconcile(self) -> ReconcileReport: ...        # inventory sync
    async def candidates(self, spec: SystemSpec) -> list[Placement]: ...  # feasible placements
    async def can_satisfy(self, placement: Placement) -> bool: ...        # pre-provision revalidation
    async def provision(self, spec: SystemSpec, placement: Placement,
                        job: ProvisioningJob) -> None: ...   # create + configure hardware
    async def install(self, job: InstallJob) -> None: ...    # OS install pipeline
    async def deprovision(self, system: LogicalSystem) -> DeprovisionOutcome: ...
    async def power(self, system: LogicalSystem, action: PowerAction) -> None: ...
    async def console_url(self, system: LogicalSystem) -> str | None: ...
```
`console_url` returns `None` for HmcProvider in MVP — see overview.md
non-goals and provisioning.md, Diagnosis floor.

- **HmcProvider** wraps hmc-mcp directly (D4). `HMCClient`,
  `create_and_stamp_lpar`, `assign_sriov_logical_port`, `map_storage`,
  `upload_iso` and `power_lpar` are exported by the `hmc_mcp.api` facade,
  which per hmc-mcp's ADR 0029 is the *only* supported import path — its
  `__all__` is an exhaustive compatibility manifest, and anything outside it
  may change without a compatibility release.

  **The MCP tool functions are not callable from Bunson.** `hmc_dlpar_proc`
  and `hmc_dlpar_mem` (`hmc_mcp.server_lpars`) and `hmc_install_lpar_os`
  (`hmc_mcp.server_vios`) are *synchronous* presentation-layer tools whose
  bodies run `asyncio.run()` (via `hmc_mcp._app._run`). Calling one from
  inside the API's running event loop raises `RuntimeError: asyncio.run()
  cannot be called from a running event loop`. Bunson must never import them.
  - **Install**: compose the async pieces directly —
    `hmc_mcp.jobs.install_lpar_job` to build the job document,
    `HMCClient.submit_job` to submit it, and
    `hmc_mcp.jobs.wait_for_submitted_job` to poll.
  - **DLPAR**: no async equivalent exists upstream at any layer; the logic
    lives only in those sync tool bodies. Bunson reimplements it against
    `HMCClient.modify_logical_partition` until upstream extracts an
    operations-layer function.

  **Unsupported-surface manifest.** Every symbol in the two paragraphs
  above except the six facade exports is unsupported surface: the install
  composition, the job-polling helpers, `set_lpar_description`, and the
  optical-media operations M4 needs (`mount_optical_media`,
  `unmount_optical_media`, `list_optical_mappings`) are all absent from
  `hmc_mcp.api.__all__`, and `submit_job`/`wait_for_job` are client methods
  outside ADR 0029's supported lifecycle allowlist (`__init__`, `__aenter__`,
  `__aexit__`, `is_logged_on`, `logon`, `logoff`). M0 records each one in a
  pinned manifest with the upstream issue that will retire it, and a CI test
  forbids importing any hmc-mcp symbol whose body calls `asyncio.run()`.
  hmc-mcp is unpublished and untagged. Pin it by git tag when one exists; until then,
  ADR 0027 permits a full-SHA pin protected by the facade-signature test. Creation of the
  upstream `v0.1.0` git tag expires either that SHA or any earlier tag pin.

  Each manifest entry has an owning upstream issue, and the entry is deleted
  when the issue closes:

  | Unsupported surface | Retired by | Blocks |
  |---|---|---|
  | Install composition (`install_lpar_job` + `submit_job`) | hmc-mcp#366 | M3 |
  | Job polling (`wait_for_submitted_job`, `wait_for_job`) | hmc-mcp#364 | M3 |
  | DLPAR reimplementation | hmc-mcp#365 | M3 |
  | `set_lpar_description` / re-stamp | hmc-mcp#376 | M3 |
  | Optical media (mount/unmount/list) | hmc-mcp#362, #363 | M4 |
  | Bulk ownership read | hmc-mcp#375 | M1 |
  | Replace the initial pin with `v0.1.0` | hmc-mcp#382 | Post-tag re-pin |

  Long-running HMC jobs are polled by Bunson against a job identifier
  persisted on `provisioning_job`, never by holding an open client for the
  duration — an install runs 30–90 minutes and must survive a worker restart,
  which `wait=True` cannot.
- **X86Provider** shells `ipmitool` for power/boot-device, writes
  pxelinux/grub configs plus kickstart/cloud-init assets into a managed
  TFTP root and serves preseed/autoinstall/kickstart over the API's HTTP
  endpoint. No separate lab-controller daemon in MVP — the monolith owns
  `/var/lib/tftpboot` via a configured path (documented deployment
  requirement).

- **FakeProvider** is a first-class third implementation, not test scaffolding:
  an in-repo simulator with deterministic inventory, controllable timing, and
  injectable faults (capacity races, stuck installs, foreign mutation, provider
  errors). It is the default backend in CI and the one the scheduler,
  provisioner and watchdog are developed against.

  Its purpose is design pressure as much as coverage. A protocol written against
  two real backends bends toward whichever is louder — here, HMC — and the
  bending is invisible until a third backend arrives and cannot fit. A third
  implementation that is trivially cheap to write is the cheapest available
  check that the seam is a real abstraction rather than an HMC wrapper with
  x86 bolted on. It also removes lab hardware from the critical path of every
  milestone that is not specifically about hardware, which is most of them.

New backends (e.g. KVM/libvirt pools, other clouds) implement the protocol;
nothing else in the codebase may branch on hardware type except provider
internals. A **provider contract suite** runs the same behavioural tests against
all three implementations, so a protocol change that only works for one is a
CI failure rather than a discovery.

### HMC session strategy

An `HMCClient` context entry performs a full HMC Logon and its exit a Logoff —
roughly 745 ms round trip, measured upstream. There is no connection pool or
session cache, and one client is not safe to share across concurrent unrelated
flows: it mutates its own transport headers on logon and can replace the
transport entirely during the legacy-port fallback. hmc-mcp's session-reuse
design is specified but unimplemented, and Bunson does not wait for it.

Rules: one client per (backend, flow) inside `async with`; one long-lived
session for a whole reconciler pass rather than one per LPAR; a separate
session per provisioning job; and a per-backend `asyncio.Semaphore` bounding
concurrent sessions against the HMC's `max web sessions` limit. Bunson always
constructs its config with `verify_ssl=True` — hmc-mcp defaults it to `False`
— and passes every credential field explicitly, because `HMCConfig` is a
settings model that otherwise falls back to ambient `HMC_*` environment
variables for anything unset, which would silently bleed one backend's
configuration into another.

Three upstream fixes support this pattern rather than change it: hmc-mcp#378
(validate the Logoff response, so a per-flow client cannot leak HMC sessions
silently), #379 (surface insecure TLS as an audit event rather than a warning
nobody reads), and #368 (a documented environment-isolated config
construction).

### Ownership stamping

Every dynamically created LPAR gets an ownership stamp in its HMC
description shaped so hmc-mcp's mutation guard recognizes it:
`[hmc-mcp owner:bunson created:YYYY-MM-DD] bunson:<job-id>:<principal>`.
The leading token parses under hmc-mcp's ownership regex, so other
hmc-mcp-based automation sharing the HMC treats Bunson-owned LPARs as
foreign-owned. The owner field is the constant `bunson`, never the requesting
principal: hmc-mcp's guard compares the token owner against the caller's
configured `agent_id`, so a per-principal owner would make Bunson's own guard
reject Bunson's own LPARs. The trailing Bunson-specific fields carry
job/principal for audit and reconciliation.

**Guard scope — narrower than it looks, and narrower still for a library
consumer.** At the operations layer hmc-mcp's guard covers delete, rename,
boot-order set/clear, decommission, SR-IOV and dedicated-PCIe assign/unassign,
vNIC add/remove, and the PCIe assignment workflow (profile tools delegate into
the same PCIe guard rather than having one of their own). It does **not** cover
`power_lpar`, DLPAR processor/memory changes, `map_storage`,
`attach_disk_to_lpar`, `upload_iso`, adapter add/delete, or `migrate_lpar`
(LPM).

Description writes are a third case and the one that bites hardest here: the
guard on them lives in the MCP tool body and the CLI body, not in any operation.
Bunson reaches `set_lpar_description` through neither, so **its own ownership
stamp writes are unguarded** and it must check the stamp itself before writing
one — the same self-check the unguarded list above requires. Fixing the layering
upstream is part of hmc-mcp#376. On a shared HMC another
hmc-mcp-based consumer can therefore power off, reshape, re-map storage, or
live-migrate a Bunson-reserved system mid-recipe without being refused.
Two consequences: Bunson checks the stamp itself before every unguarded
mutation it performs, and it treats the resulting states as the host-loss
class already defined in provisioning.md — a reserved system that moves or
loses power under it aborts the recipe rather than reporting a pass. Closing
the gap upstream is hmc-mcp#369 (epic): the classification rule is #370, and
power, storage/adapters and LPM are #371, #372 and #373.

Mechanics: `create_and_stamp_lpar` writes only the bare
`[hmc-mcp owner:…]` token; Bunson appends its `bunson:<job-id>:<principal>`
suffix in a second write via `set_lpar_description`, constrained to the HMC's
printable-ASCII, no-record-delimiter description rules. That function is
unsupported surface (see the manifest above) and SSH-only, and there is no
supported re-stamp operation upstream at all — both are pinned in M0 and
tracked against upstream issues.

**Three stamp states, not two.** Upstream stamping is best-effort: it swallows
its own failures and reports the outcome on the creation result rather than
raising. So a Bunson-created LPAR can carry a full token, a *bare* token
(the second write was interrupted), or **no token at all**. The last case is
the dangerous one — the naive rule below would classify it as `foreign`,
leaving a real LPAR consuming real CEC capacity that Bunson will never
schedule and never reclaim.

Classification rule: an LPAR is Bunson-owned if its description carries
the `[hmc-mcp owner:bunson …]` token **or** its `hmc_uuid` matches a
`ProvisioningJob` row — Bunson records the UUID at create time precisely so an
unstamped LPAR is still recoverable. A bare or missing token on a
UUID-correlated LPAR is completed or re-stamped by the startup sweep; the
creation result's stamp flag is checked at provision time and re-stamped
immediately rather than deferred. Descriptions carrying a foreign
`[hmc-mcp owner:…]` token are imported as `foreign` (tracked, not schedulable,
never mutated); an unstamped LPAR with no matching provisioning job is
`foreign` until claimed by an admin.

**Reconciler cost.** The description field is read over SSH, one LPAR per
`lssyscfg --filter` invocation, and hmc-mcp opens a fresh SSH connection per
invocation — so the naive pass is one HMC login per LPAR per sweep, which does
not survive a real lab. The reconciler instead issues one bulk
`lssyscfg -r lpar -m <system> -F name,description` per CEC per pass and caches
stamps in Postgres, re-verifying over SSH only immediately before a mutation.
**Transport is provider-internal.** Which mechanism serves the description —
the REST LPAR resource or `lssyscfg` over SSH — is `HmcProvider`'s choice and
changes nothing outside it. The rule above is written against the token, not
against a transport, and holds either way.

Two upstream notes attach to that choice rather than to the design.
hmc-mcp#374 records that the library disagrees with itself about whether REST
serves the field: one code path reads it from the REST resource while the SSH
reader's docstring says it is not exposed there. Whichever is true, Bunson's
first reconciler run against a real HMC settles it, and M1's exit criterion is
that run. And hmc-mcp#375 asks upstream for a bulk read because the per-LPAR
helper opens a fresh SSH connection per call — Bunson does not wait for it, and
issues one `lssyscfg -r lpar -m <system> -F name,description` per CEC itself.

## Failure model

- Every provisioning step is idempotent-or-compensating; each step records its
  undo action on the `provisioning_job` row at entry.
- Provider call failures mark the step `failed` with the provider error verbatim;
  the provisioner retries transient classes (network/timeout) with capped
  backoff, never semantic ones (capacity conflict → re-run scheduler instead).
- A crashed worker leaves rows in non-terminal states. Every backend-mutating
  step declares a **verification predicate** — a cheap probe answering "did
  this already take effect?" (does the LPAR UUID exist, is the address
  allocated, is the media attached). The startup sweep evaluates the predicate
  against the backend and re-drives only steps proven not to have landed, then
  fails the rest by deadline. Re-driving blindly is how a crash mid-create
  becomes two LPARs, or a crash mid-delete deletes a system someone else has
  since been given. The same rule, with a wider blast radius, governs
  restore-from-backup: a restored database is stale against real hardware, so
  a restore quarantines every non-terminal job until a reconcile pass has run.
- Watchdog marks systems `broken` after repeated failed power/install attempts,
  with status_reason — same semantics as Beaker's automated→broken.

## Deployment requirements

Moved to [operations.md](operations.md), together with data lifecycle,
recovery and observability.
