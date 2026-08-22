# Architecture

## Topology

```
                OIDC IdP
                   │ tokens (humans: code+PKCE, agents: client-credentials)
    CLI ───────────┤
    MCP server ────┤──►  bunson-api (FastAPI, single process)
    curl/CI ───────┘          │
                              │ SQLAlchemy 2 (asyncpg)
                        Postgres
                              ▲
              in-process asyncio workers (lifespan-managed):
               reconciler · scheduler · provisioner · executor · watchdog
                              │
              BackendProvider (protocol)
               ├── HmcProvider      → hmc_mcp.api → HMC REST (+SSH fallback)
               └── X86Provider      → ipmitool / SSH + TFTP+HTTP boot assets
```

One deployable process. Workers are asyncio tasks started in the app lifespan;
MVP targets a single lab/site. The worker loop boundaries (all state in
Postgres, no in-memory scheduling truth) keep a future service-split open
without designing for it now.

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
| **executor** | Run the async command queue: power actions, boot config, tmt launches; per-system serialization and quiescent periods (pattern taken from Beaker's beaker-provision) |
| **watchdog** | Expiry of reservations, recipe timeouts, stuck-install detection |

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
- **HmcProvider** wraps hmc-mcp directly (D4): `HMCClient`,
  `create_and_stamp_lpar`, SR-IOV logical port assignment
  (`assign_sriov_logical_port`), `map_storage`, `upload_iso`, `power_lpar`
  — these are exported by the `hmc_mcp.api` facade; `hmc_dlpar_proc`/
  `hmc_dlpar_mem` (server_lpars.py), `hmc_install_lpar_os`
  (server_vios.py), and `wait_for_submitted_job`/`wait_for_job` (jobs.py)
  live outside it. M0 pins exact module paths for every import and flags
  the facade gap upstream to hmc-mcp. Long-running HMC jobs use hmc-mcp's
  polling (`wait_for_job`); Bunson wraps these as cancellable tasks with
  its own deadlines recorded on `provisioning_job`.
- **X86Provider** shells `ipmitool` for power/boot-device, writes
  pxelinux/grub configs plus kickstart/cloud-init assets into a managed
  TFTP root and serves preseed/autoinstall/kickstart over the API's HTTP
  endpoint. No separate lab-controller daemon in MVP — the monolith owns
  `/var/lib/tftpboot` via a configured path (documented deployment
  requirement).

New backends (e.g. KVM/libvirt pools, other clouds) implement the protocol;
nothing else in the codebase may branch on hardware type except provider
internals.

### Ownership stamping

Every dynamically created LPAR gets an ownership stamp in its HMC
description shaped so hmc-mcp's mutation guard recognizes it:
`[hmc-mcp owner:bunson created:YYYY-MM-DD] bunson:<job-id>:<principal>`.
The leading token parses under hmc-mcp's ownership regex, so other
hmc-mcp-based automation sharing the HMC treats Bunson-owned LPARs as
foreign-owned and refuses destructive and adapter-assignment mutations
(delete, rename, description overwrite, decommission, SR-IOV/vNIC/dedicated-
slot paths). Scope limit: upstream hmc-mcp does not guard DLPAR resource
changes (`hmc_dlpar_proc`/`hmc_dlpar_mem`) — those remain advisory-only on a
shared HMC, flagged upstream alongside the facade gap. The trailing
Bunson-specific fields carry job/principal for audit and reconciliation.

Mechanics: `create_and_stamp_lpar` writes only the bare
`[hmc-mcp owner:…]` token; Bunson appends its `bunson:<job-id>:<principal>`
suffix in a second write via hmc-mcp's `set_lpar_description` (module path
pinned in M0), constrained to the HMC's printable-ASCII, no-record-delimiter
description rules. The reconciler treats any description carrying the
`[hmc-mcp owner:bunson …]` token — with or without the appended suffix — as
Bunson-owned (a bare token means stamping was interrupted; the startup sweep
completes it); descriptions carrying a foreign `[hmc-mcp owner:…]` token
are imported as `foreign` (tracked, not schedulable, never mutated);
unstamped unknown LPARs are tracked as `foreign` until claimed by an admin.

## Failure model

- Every provisioning step is idempotent-or-compensating; each step records its
  undo action on the `provisioning_job` row at entry.
- Provider call failures mark the step `failed` with the provider error verbatim;
  the provisioner retries transient classes (network/timeout) with capped
  backoff, never semantic ones (capacity conflict → re-run scheduler instead).
- A crashed worker leaves rows in non-terminal states; startup sweep re-drives
  or fails them by deadline.
- Watchdog marks systems `broken` after repeated failed power/install attempts,
  with status_reason — same semantics as Beaker's automated→broken.

## Deployment requirements (MVP)

- One host running bunson-api; Postgres; network reachability to HMC(s) (TCP
  443/12443 + SSH) and to lab management networks for IPMI/PXE.
- TFTP root directory (can be a mounted share) reachable by lab networks.
- DHCP for PXE networks: either the lab's existing DHCP sets
  `next-server`/`filename` toward Bunson's TFTP root, or Bunson-managed
  proxyDHCP (dnsmasq) on those segments — ownership is a per-site decision
  recorded in backend config; without one of these, netboot never starts.
- Reverse reachability: networks hosting provisioned/installing systems must
  route to bunson-api's HTTPS endpoint (asset serving, agent enrollment and
  callbacks), and runner-mode tests require SSH from the runner host to
  reserved systems. Firewalling these surfaces only as opaque install
  timeouts — the hardest failure class to diagnose.
- x86 boot firmware: BIOS machines netboot via PXE/TFTP; UEFI machines need
  UEFI-HTTP-boot or TFTP-capable firmware — recorded per machine at
  registration (see provisioning.md, x86).
- NIM master pre-configured with SPOT/lpp_source resources per supported image.
