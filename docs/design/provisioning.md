# Provisioning

Provisioning is the critical deliverable. Every pipeline is a persisted state
machine on `ProvisioningJob` with per-step undo hints; the provisioner worker
drives it, hmc-mcp supplies the HMC operations.

## PowerVM (HmcProvider)

### Creation + hardware configuration

1. `create_lpar` — `create_and_stamp_lpar` (REST, SSH fallback on 406); its
   ownership token covers only hmc-mcp's bare `[hmc-mcp owner:…]` form, so
   a second `set_lpar_description` write appends Bunson's
   `bunson:<job-id>:<principal>` suffix (see architecture.md, Ownership
   stamping).
2. CPU/MEM — set at create from placement plan; later changes via DLPAR when
   RMC is active. Upstream exposes DLPAR only as synchronous MCP tools that
   cannot be called from the API's event loop, and offers no async equivalent
   at any layer, so Bunson drives the resource-change document against
   `HMCClient.modify_logical_partition` itself until upstream extracts one
   (hmc-mcp#365; see architecture.md, BackendProvider protocol).
3. Address acquisition — the zone's `IpamProvider` allocates an address on each
   `Network` the spec's nics resolve to, creating the `AddressAllocation` row
   before the address is used and recording its release as the step's undo hint
   (networking.md). This happens before networking configuration because both
   install paths need the address: NIM takes it as a job parameter, cloud-init
   bakes it into the seed.
4. Networking — per spec:
   - `virt_eth`: virtual Ethernet adapter on the CEC vswitch w/ VLAN tag;
   - `sriov`: SR-IOV logical port creation on the chosen physical port
     (`operations_pcie` assign; RMC-gated dynamic path) with VLAN; capacity
     check against `configured_vfs`.
5. Storage — vSCSI mapping to VIOS volume/disk (`map_storage`) sized per spec;
   NPIV: create vFC adapter (fabric zoning itself out of scope for MVP).
6. Dedicated PCIe — assign slot via `operations_pcie` dedicated-slot path.

### Install method A: NIM (D2)

The HMC's `InstallLPAR` job carries **only** network parameters — NIM server
IP, gateway, netmask, client IP, VLAN, timeout. It selects no SPOT, no
lpp_source, no bosinst resource, and defines no client; it assumes the NIM
master already has this machine defined with its resources allocated. Since
Bunson creates LPARs that did not exist a minute ago, something must do that
NIM-side work per install, and it is Bunson (see overview.md non-goals and
`NimProvider` below). The prerequisite contract is being documented upstream as
hmc-mcp#380, and hmc-mcp#381 checks whether the HMC's job in fact accepts more
than those six parameters — if it does, `NimProvider` shrinks.

1. **NIM preflight** — `NimProvider` connects to the image's NIM master over
   SSH and verifies reachability and that the image's SPOT and lpp_source
   resources exist. Failing here makes an unsatisfiable request a scheduling
   blocker instead of a two-hour install timeout with no console to explain it.
2. **Define the client** — `NimProvider` defines the machine object for the
   new LPAR and allocates the image's SPOT/lpp_source plus the `script`
   customization resource. That script is the access-injection mechanism: at
   first boot it fetches the enrollment token and SSH keys from Bunson's asset
   endpoint and installs bunson-agent, which is what makes the post-install SSH
   probe and runner-mode tmt possible.
3. **Submit the install job** — build the `InstallLPAR` job document with the
   allocated client IP, gateway, netmask and VLAN, submit it, and poll it by a
   job identifier persisted on `provisioning_job`. Bunson holds its own
   deadline; it does not hold an open HMC client for the 30–90 minute install,
   which would not survive a worker restart.
4. **Post-install verify** — RMC active state poll → SSH reachability probe →
   mark `ready`.
5. **Deallocate** — release the NIM resources and remove the client definition,
   recorded as an undo hint so a failed install cleans up after itself.

**Diagnosis floor.** An install that fails before the agent enrolls leaves
Bunson with the HMC job status and its reference codes, and nothing else.
There is no console capture in MVP: hmc-mcp has no vterm support of any kind,
and its SSH transport runs one-shot non-interactive commands that structurally
cannot host `mkvterm`. Building bounded console capture is real work with real
hazards (one vterm per partition, a leaked session blocks the operator's own
console, stray stdin acts on a partition sitting at a firmware prompt) — it is
prototyped in Bunson against live hardware before anything is promised, and
`console_url` returns `None` for HmcProvider until then (hmc-mcp#385 tracks
upstreaming it once proven). This is stated plainly because opaque install
timeouts are the hardest failure class in the system and nobody should design a
UI or a runbook assuming a console exists.

### Install method B: ISO + cloud-init (D2)

1. `upload_iso` into VIOS virtual media library (hmc-mcp brokered-file
   protocol; URL must match the configured host allowlist). Bunson verifies the
   source against the Image's registered digest before upload — the allowlist
   says where a file may come from, the digest says what it must be
   ([security.md](security.md)).
2. Attach virtual optical media to the LPAR; attach cloud-init seed
   (NoCloud ISO generated by Bunson with instance metadata: hostname, keys,
   **bunson agent enrollment token**, network config) as a second vSCSI optical.
3. Set boot order to the optical device (`PendingBootString`), power on.
4. Wait for bunson-agent callback (agent phones home over HTTPS with the
   enrollment token) or deadline-expires → failed install.
5. Eject media, reset boot order to disk.

The attach and eject steps use upstream's optical-media operations
(`mount_optical_media`, `unmount_optical_media`, `list_optical_mappings`).
These are shipped and async but are **not exported** from `hmc_mcp.api` — an
upstream manifest drift, not a design choice — so they enter Bunson's
unsupported-surface manifest and their export is an M4 prerequisite
(hmc-mcp#362 resolves a duplicated operation first, then #363 exports them).

### Deprovisioning

- Ephemeral: quiesce → deactivate → `delete_lpar`; SR-IOV ports unassigned,
  vSCSI mappings removed and address allocations released first (undo hints
  collected during provision), Bunson-managed DNS records torn down.
- Persistent: power off, clear secrets/seed, rewrite the system's
  AccessPolicy to the pool-marker state (creator grants dropped), stamp
  description back to pool marker; optional `reprovision` release action.
  Agent-credential revocation is deferred to the next handover (token push,
  then revoke) and bounded by watchdog expiry if no handover occurs — see
  scheduling.md, Reservation handover.

### Power

Via command queue → `power_lpar` (on/off, bootmode), HMC `lssyscfg` state
polls verify effect. Quiescent period per system. `power_lpar` is **not**
ownership-guarded upstream, so on a shared HMC Bunson verifies the stamp
itself before every power action — and must assume other automation can power
its systems without being refused (architecture.md, Ownership stamping).

## x86 (X86Provider)

1. Placement picks a registered physical machine matching static shape.
2. PXE: at placement, X86Provider downloads the Image's `pxe`-variant
   kernel/initrd (and rootfs when stage 2 needs it) from the registry URLs,
   **verifies each against the Image's registered digest**, and only then
   stages it into the managed TFTP root. It writes the grub2/pxelinux config
   keyed by MAC beside them — only for MACs in Bunson's inventory, never a
   wildcard default entry, and a `shared` zone forbids Bunson-managed
   proxyDHCP outright ([networking.md](networking.md), coexistence). The
   zone's DHCP or Bunson-managed proxyDHCP must point booting machines at that
   TFTP root; ownership is recorded per zone. Firmware prerequisite:
   BIOS machines boot via PXE/TFTP; UEFI machines use UEFI-HTTP-boot or
   TFTP-capable firmware — recorded per machine at registration. Render
   kickstart/preseed/autoinstall from template + system facts; serve the
   installer answer files over HTTPS (boot config points at Bunson's asset
   endpoint).
3. Power: `ipmitool chassis bootdev pxe` + `power on` via command queue.
4. Install completion: agent callback (same bunson-agent as ppc64le ISO path)
   or installed-marker file via the provisioning hook; then post-install
   network verification.
5. Release: default `reprovision`-to-idle or power_off per ReleaseAction;
   TFTP entry cleared.

## bunson-agent

Small cross-arch agent (static binary / RPM+deb).

**Versioning.** The agent carries a protocol version, declares it at enrollment
and on every heartbeat, and the server declares a minimum supported version.
Agents are baked into install media and then live indefinitely on persistent
pooled systems, so the fleet is always of mixed vintage; handover and
reprovision are the upgrade points. An agent below the minimum is refused and
its system routed to reprovisioning rather than left silently broken.

**Bootstrap.** Delivery: the install path hands the agent to the freshly
installed OS — NIM `script` cust resource (ppc64le/NIM), cloud-init seed
package URL (ppc64le/ISO), kickstart/preseed package stanza (x86) — all
fetching the binary from Bunson's asset endpoint. TLS: the seed/cust asset
pins the org CA (or Bunson's serving cert) so first contact is trusted.
Enrollment: single-use short-TTL token (minted at install-job creation).
Post-enrollment: enrollment mints an install-scoped agent credential
(system-bound, revocable at deprovision) used for heartbeats, log streaming,
and results — distinct from principal authz; the API records its calls with
client class `agent-system` in AuditLog.

**Duties.**
1. Enrolls with a per-install token (minted at install-job creation,
   single-use; TTL covers the full install deadline — per-image config,
   default 2h).
2. Reports install-complete and heartbeat (uptime, kernel, detected
   hardware deltas — feeds inventory events for x86 disks/NICs).
3. For recipes: pulls tmt plan refs, streams logs/results (or hands off to a
   tmt runner — see below).

## Test execution (tmt, D1)

Two execution modes per Recipe:

- **runner** (default): tmt runs in a container on a registered **runner host**
  with the connect provision method (`--how connect --guest <reserved-system>`,
  plus SSH user/key from the enrollment-injected credential); works for both
  LPARs and x86, and recipe roles map onto tmt multihost guest roles.

  Runner hosts are first-class registered resources (`RunnerHost`), not the
  control-plane host: they run user-supplied test plans from arbitrary git
  repositories, so they must have no route to the HMC, IPMI networks, or
  Postgres ([security.md](security.md)). Each declares the zones it can reach
  and a concurrency cap.

  A recipe leases a slot (`RunnerLease`) before dispatch. **Runner reachability
  is a candidate predicate; slot availability is not** — gating candidacy on
  free slots would make a saturated pool look unschedulable and trip the
  `max_wait` failure, when the correct behaviour is a short queue. So a recipe
  can be placed and provisioned and then sit in `queued-for-runner` with its own
  blocker string. The cost is real and accepted: a provisioned system can idle
  waiting for a runner, bounded by a configurable maximum queue wait after which
  the recipe aborts and the system is released.
- **on-system**: for tests needing local context, the recipe instructs
  bunson-agent to execute tmt plans locally inside a container on the system.
  This is a **per-pool opt-in**, not a default: test code then runs alongside the
  agent's system-bound credential. Acceptable because that credential is
  worthless on any other system and the tenant already has root, but it is a
  pool owner's decision.

Results flow back through the API into the Result tree; watchdog enforces
recipe deadlines and extends on request.

## Failure handling summary

| Failure | Action |
|---|---|
| Reserved system transitions to removed/broken while a recipe is active (host loss, CEC maintenance, foreign deletion) | executor aborts the recipe with outcome `aborted/system-loss`, fires RecipeSet sibling abort and releases siblings — no pass-by-absence |
| Capacity race at provision | re-validate via `can_satisfy`, re-place once, else fail request back to scheduler |
| Install timeout | fail step, record the HMC job status and reference codes (no console capture exists — see Diagnosis floor), deprovision if ephemeral, mark attempt |
| Agent never calls home | deadline → failed install, keep LPAR for debug window, then cleanup |
| Reconciler finds deleted/foreign LPAR owned by Bunson | InventoryEvent + mark system removed/broken; open provisioning jobs cancelled |
| Power failure ×N | mark `broken` + status_reason (Beaker semantics) |
| Bunson-created LPAR found carrying a bare or missing ownership stamp | correlate `hmc_uuid` against `ProvisioningJob`; re-stamp on match, quarantine as `foreign` with an InventoryEvent on no match — never leave it unschedulable and unreclaimed |
| NIM preflight fails (master unreachable, SPOT/lpp_source missing) | fail the request at scheduling time with a blocker report; never create hardware for an install that cannot run |
| Address allocation fails or the prefix is exhausted | fail the step, compensate any addresses already taken for this job, return the request to the scheduler with an exhaustion blocker; the pool's replenishment reverse-matches |
| Address leased but the job died before binding it | orphan sweep reclaims the lease and records an InventoryEvent for the drift |
| Foreign mutation of an unguarded operation (power, DLPAR, storage re-map, LPM) on a reserved system | reconciler raises an InventoryEvent and the executor treats it as the host-loss class above |
| Non-terminal provisioning job found after restore-from-backup | quarantine the job, run a reconcile pass, then evaluate each step's verification predicate before re-driving anything |
