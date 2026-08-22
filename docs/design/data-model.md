# Data Model

Postgres via SQLAlchemy 2.0; Alembic migrations from day one. Field names
indicative; entities and relationships normative.

## Inventory

### Physical layer

- **Site** — organisational lab/location grouping (`name`, `timezone`, `contact`).
- **Zone** — the unit of network and hardware heterogeneity and the primary scope
  for backends, networks, runners and systems (`site_id`, `name`, `kind`:
  `dedicated` | `shared`, `addressing_mode`: `pool` | `external_dhcp` | `netbox`,
  IPAM provider config reference, `dns_domain`, boot-network ownership flag).
  A site holds many zones; a zone may span sites. Normative definition in
  [networking.md](networking.md).
- **Backend** — registered provider instance (`kind`: `hmc` | `x86`,
  `zone_id`, config reference; site derived from the zone). One HMC = one Backend.
- **Cec** (managed Power system) — `backend_id`, `hmc_uuid` (unique),
  `name`, `serial`, `model`, `state`, technical capacity fields:
  sockets/cores configured, shared-pool total/available proc units, memory
  total/available, `degraded_reason`. All technical facts HMC-owned (D6).
- **PciAdapter** — physical adapter: `cec_id`, `slot`, `kind`
  (`sriov_pf` | `dedicated`), `vendor_id`, `device_id`, `description`.
  Dedicated slots that are assignable to LPARs appear here too (`kind=dedicated`).
- **SriovPort** — physical port on a PF: `adapter_id`, `port_id`,
  `max_vfs`, `configured_vfs`, `link_state`. Reconciler-owned.

### Logical layer

- **LogicalSystem** — the schedulable unit, either kind:
  - `kind=lpar`: `cec_id`, `hmc_uuid`, `lifecycle_policy`
    (`ephemeral` | `persistent`), `ownership_token` (NULL ⇒ foreign),
    current CPU/MEM (min/desired/max), state.
  - `kind=physical` (x86): `backend_id`, MAC(s), `ipmi_address`,
    `ipmi_secret_id` (FK to **Secret**), `arch` (x86_64/aarch64),
    boot firmware (`bios` | `uefi`, recorded at registration).
  - Common: `fqdn`, `zone_id` (site derived), `arch`, `status` (`automated` | `manual` |
    `broken` | `removed`, Beaker-compatible), `scheduler_status`
    (`idle` | `pending` | `reserved`), `location`/notes (manual-only fields),
    `agent_version` / `agent_protocol_version` / `agent_last_seen` (agent-reported;
    the protocol version is what the minimum-supported check reads).
- **NicPort** — logical network view used for matching: for SR-IOV a
  `SriovPort` + VLAN range; for virtual NICs a vswitch/VLAN listing per CEC.
  Carries `network_id`, so VLAN matching resolves through a zone's `Network`
  rather than through a bare integer — the same VLAN ID means different things
  in different zones.
- **StoragePool** — VIOS volume groups / SSP per CEC (name, available GiB);
  x86: local disks per machine (**Disk**: model, size bytes, sector size).

### Networking and addressing

Normative definitions in [networking.md](networking.md); entities here.

- **Network** — `zone_id`, `name`, `vlan_id`, `kind` (`provisioning` | `data` |
  `management`), `dns_domain`, `mtu`. What a SystemSpec nic constraint resolves to.
- **Prefix** — `network_id`, CIDR, `family` (v4 | v6), gateway, `ipam_source`
  (`local` | `netbox`), external id.
- **AddressPool** — `prefix_id`, allocatable ranges, exclusions. Present only in
  `pool` addressing mode.
- **AddressAllocation** — `prefix_id`, `address`, `logical_system_id`, `nic_ref`,
  `provisioning_job_id`, `state` (`leased` | `bound` | `releasing` | `orphaned`),
  `lease_expires_at`, `external_id`, `hostname`. This row is the undo hint for the
  address-acquisition provisioning step and the target of the orphan sweep.
- **DnsRecord** — `allocation_id`, name, type, `managed_by` (`bunson` | `external`).
  The `managed_by` split is what stops a release deleting a record Bunson only
  observed.

### Provenance rule (D6)

Technical facts (capacity, ports, LPAR existence/CPU/MEM) are reconciler-
owned columns: API writes to them are rejected with 409; the reconciler
overwrites at each sync and records drift events into **InventoryEvent**
(system, field, old, new, source). Manual fields (location, notes, owner
tags) are human-owned and never touched by reconciliation. Conflict resolution
is therefore structural, not procedural.

Two columns are neither, and saying so keeps the rule honest:

- **`NicPort.network_id`** is an *operator mapping on a reconciler-owned row*.
  The reconciler discovers the port and its VLAN; only a human knows which
  `Network` in which zone that VLAN corresponds to. The mapping is
  human-owned and survives reconciliation; everything else on the row does not.
  An unmapped port is visible in inventory and never a scheduling candidate,
  which makes the gap explicit rather than silently unschedulable.
- **`LogicalSystem.fqdn`** has two sources. For a statically registered system
  it is a manual field as before. For a dynamically provisioned one it is
  derived from the `AddressAllocation` and its `DnsRecord`, written by the
  provisioner and cleared at deprovision. The column records which, so nothing
  has to guess whether a human or a provisioning job owns the name.

## Requesting

- **SystemSpec** (embedded JSON, validated by pydantic) — what a user asks for:
  ```json
  {
    "spec_version": 1,
    "arch": "ppc64le", "kind": "lpar",
    "zone": "lab-a-prod | any",
    "cpu": {"mode": "dedicated|shared", "min": 2, "desired": 4},
    "memory_gib": {"min": 32, "desired": 64},
    "nics": [{"type": "sriov", "network": "prov-42", "count": 2},
             {"type": "virt_eth", "network": "mgmt-10"}],
    "disks": [{"type": "vscsi|npiv", "size_gib": 100}],
    "pcie": [{"kind": "dedicated_slot", "device_class": "gpu"}],
    "lifecycle_policy": "ephemeral|persistent",
    "affinity_group": "optional"
  }
  ```
  A nic names a `Network`, not a bare VLAN id — VLAN numbers are only unique
  within a zone. `spec_version` exists because specs persist as JSONB inside
  durable Recipes and must stay replayable as the schema evolves.
  Stored as JSONB with a GIN index on flattened constraint paths so candidate
  queries stay in SQL.
- **Request** — standalone "give me a system" ask (interactive reservation)
  or embedded in a Recipe. State machine: `pending → matched → provisioning →
  ready → reserved/released`, plus `failed/cancelled`.

## Jobs & results (D1)

Beaker's hierarchy, trimmed:

- **Job** — owner principal, `retention_class` (FK to **RetentionClass**),
  product/tag, overall result.
- **RetentionClass** — named policy: `name`, `results_ttl`, `logs_ttl`,
  `artifacts_ttl`, `is_default`. Swept by the `gc` worker; `AuditLog` and
  `InventoryEvent` have independent floors and are not governed by it
  ([operations.md](operations.md)).
- **RecipeSet** — group of recipes that must be scheduled together
  (multi-host); rolls up status; abort semantics propagate to siblings —
  including host-loss mid-run (see provisioning.md failure handling).
- **Recipe** — one system's role: `system_spec` (SystemSpec), install spec
  (image + install method + kernel options), `role` (`client`/`server`/
  `standalone`), tmt plan pointer, timeout, reservation request
  (`on_success`/`on_fail` keep-for-duration; condition set inspired by
  Beaker's `onabort`/`onfail`/`onwarn`/`always`, trimmed).
- **tmt plan pointer** — `{git_url, git_ref, plan_name}`; fmf metadata lives
  in git (D1). No task repo server-side.
- **Watchdog** — per running recipe: deadline, extension records.
- **Result tree** — RecipeResult → TaskResult (tmt test) → individual Result
  rows with outcome (`pass/fail/info/warn/error`) + **LogRef**s.
- **LogRef** — `log_id` (opaque UUID), `owner_kind`/`owner_id`, `backend`
  (`fs` | `object`), `locator` (internal, never client-visible), `size`,
  `content_type`, `expires_at`. Clients see only `/logs/{log_id}`; where the
  bytes live is resolved server-side, so the MVP filesystem backend becomes
  object storage later with no schema or client change.

## Reservations & access

- **Reservation** — `logical_system_id`, `principal`, `start`, `finish`,
  `type` (`manual` | `recipe`), active flag. Current-reservation lookup is a
  partial unique index.
- **Loan** — `logical_system_id`, `principal`, start/finish, comment;
  restricts scheduling to loanee's jobs (Beaker semantics).
- **User / Group** — mirrored from OIDC claims at token validation
  (JIT provisioning; groups = claim-mapped). Every principal row carries
  `kind` (`human` | `agent`) purely for audit/display — permissions do not
  depend on it (D5).
- **AccessPolicy / AccessPolicyRule** — grant `Permission`
  (`view`, `reserve`, `provision`, `control`, `edit_system`, `edit_policy`,
  `loan_self`, `loan_any`) to user/group/everyone; policies attach per
  LogicalSystem, per **SystemPool** (ad-hoc group of systems whose policy
  unions into the effective policy — settled decision **D9**, overview.md —
  and which carries `reuse_policy`: `handover` (default) or
  `reprovision-always`, governing persistent-reuse handover; see
  scheduling.md),
  per **Backend** (carries only the `provision` grant — the
  authorization for creating systems on that backend's capacity),
  and per **Zone** (carries only `view`, `reserve` and `provision`). The Zone
  attachment composes differently from the others: system and pool policies
  union, and the zone policy **intersects** — see api-and-agents.md,
  Authorization, and ADR 0010.
- **AuditLog** — actor principal, client class from the canonical
  enumeration `cli` | `mcp` | `http` | `internal-worker` | `agent-system` |
  `local-admin`, action, target, diff summary. Written for every mutation,
  including worker, agent-system, and break-glass calls. Other documents
  reference this list; they do not re-enumerate it.

## Execution plumbing

- **Secret** — encrypted credential at rest: `kind` (`hmc` | `ipmi` | `nim` |
  `netbox` | `oidc_client` | `runner_ssh`), `scope_kind`/`scope_id`, `ciphertext`,
  `nonce`, `key_version`, `created_at`, `rotated_at`. There is no plaintext column
  at any point ([security.md](security.md)).
- **CredentialVerifier** — bearer credentials Bunson issues but never stores:
  enrollment tokens, agent system-bound credentials, handover tokens, the
  break-glass secret. `verifier_hash`, `algo`, `scope`, `expires_at`,
  `single_use`, `consumed_at`. Deliberately a separate entity from `Secret` so
  that "cannot be decrypted" is structural rather than conventional.
- **RunnerHost** — registered execution host for runner-mode tmt: `fqdn`,
  `zones_reachable` (many-to-many — one runner may serve several zones),
  `concurrency_cap`, `state` (`enabled` | `draining` | `disabled` |
  `unreachable`), container runtime info, `last_heartbeat`.
- **RunnerLease** — `runner_host_id`, `recipe_id`, `acquired_at`, `expires_at`.
  A partial unique index enforces the cap; the executor acquires with
  `SELECT ... FOR UPDATE SKIP LOCKED` like every other queue.
- **Command** — async command queue row (power/boot/console actions):
  system, action, payload, status, quiescent period, delay_until. Executor
  serializes per system.
- **ProvisioningJob** — provisioner state machine row: request/recipe,
  placement, step list with per-step status, undo hint and
  **`verification_predicate`** (the probe that answers "did this already take
  effect?", read by crash and restore sweeps before re-driving), deadlines,
  ownership token, `hmc_uuid` captured at create time (what makes an unstamped
  LPAR recoverable — ADR 0002), `address_allocation_id`, and `epoch` to
  distinguish a resumed generation after a restore.
- **IdempotencyRecord** — `key`, `principal_id`, `endpoint`,
  `request_fingerprint`, `response_status`, `response_body`, `created_at`,
  `expires_at`; unique on (principal, endpoint, key). What stops a retried
  `POST /requests` from provisioning hardware twice.
- **Installation** — one OS-install attempt: image, method (`nim` | `iso`),
  rendered asset refs, started/finished, failure reason.
- **Image** — registry entry: name, arch, variants:
  - `nim`: NIM master address + credentials ref, SPOT and lpp_source resource
    names, and the `script` customization resource. The HMC's install job
    consumes none of these — it takes only network parameters — so they are
    consumed by Bunson's `NimProvider`, which defines the client and allocates
    the resources over SSH before the job is submitted (see provisioning.md),
  - `iso`: source URL (validated against hmc-mcp's ISO allowlist config),
    cloud-init seed strategy,
  - `pxe`: kernel/initrd/rootfs URLs + kickstart/preseed/autoinstall template id.

## Enumerations

Mirroring Beaker where operators expect it: `SystemStatus`
(automated/manual/broken/removed), `SchedulerStatus` (idle/pending/reserved),
`ReleaseAction` (power_off / leave_on / reprovision), `TaskOutcome`.

Bunson-specific: `ZoneKind` (dedicated/shared), `AddressingMode`
(pool/external_dhcp/netbox), `AllocationState`
(leased/bound/releasing/orphaned), `SecretKind`, `RunnerState`
(enabled/draining/disabled/unreachable).
