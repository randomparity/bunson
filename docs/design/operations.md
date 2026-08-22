# Operations

Deployment requirements, data lifecycle, recovery, and observability.

## Deployment requirements (MVP)

- One host running bunson-api; Postgres; network reachability to HMC(s) (TCP
  443/12443 + SSH) and to lab management networks for IPMI/PXE.
- TFTP root directory (can be a mounted share) reachable by lab networks.
- DHCP for PXE networks: either the lab's existing DHCP sets
  `next-server`/`filename` toward Bunson's TFTP root, or Bunson-managed proxyDHCP
  (dnsmasq) on those segments — ownership is a per-zone decision recorded in zone
  config, and a `shared` zone forbids Bunson-managed proxyDHCP
  ([networking.md](networking.md)). Without one of these, netboot never starts.
- Reverse reachability: networks hosting provisioned/installing systems must route to
  bunson-api's HTTPS endpoint (asset serving, agent enrollment and callbacks).
  Firewalling these surfaces only as opaque install timeouts — the hardest failure
  class to diagnose, and the one with no console behind it (ADR 0003).
- At least one runner host per zone whose recipes use runner mode: a container
  runtime, SSH reach to reserved systems in that zone, HTTPS reach to bunson-api — and
  deliberately **no** route to the HMC, IPMI networks, or Postgres
  ([security.md](security.md)).
- Per-zone reachability from bunson-api to that zone's IPAM provider (NetBox) and, for
  NIM images, to the NIM master over SSH.
- A secret-store key supplied to the process at start, from outside the database.
  **A database backup alone is not sufficient to restore the system** — the key is
  backed up separately, and losing it means re-entering every credential.
- x86 boot firmware: BIOS machines netboot via PXE/TFTP; UEFI machines need
  UEFI-HTTP-boot or TFTP-capable firmware — recorded per machine at registration.
- NIM master pre-configured with SPOT/lpp_source resources per supported image;
  Bunson performs the per-install client definition (ADR 0011) but not resource
  registration.

## Dependency management

hmc-mcp is consumed as a library, pinned by **git tag** when one exists. It is
unpublished, untagged at time of writing, and statically versioned, so a version string
carries no information. ADR 0027 permits a temporary full-SHA pin protected by the
facade-signature test. Creation of the upstream `v0.1.0` git tag expires either that SHA
or any earlier tag pin. Its runtime dependencies are exactly pinned upstream (`httpx`, `pydantic`,
`pydantic-settings`, `asyncssh`), which constrains Bunson's own resolution: today
those pins are the latest releases of each and resolve cleanly alongside FastAPI,
SQLAlchemy 2 and Psycopg 3 (ADR 0027), so the constraint is latent rather than active. It becomes
active the first time either project needs a version the other has not moved to.

Bunson's CI asserts the coupling rather than assuming it: import-path discipline
against the manifest, presence of each consumed symbol in `hmc_mcp.api.__all__`, no
imports of anything whose body calls `asyncio.run()`, and a version floor.

The upstream work Bunson depends on is filed and tracked: hmc-mcp#361 is the facade
completeness epic (#362–#368), #369 the ownership-guard epic (#370–#373), and #374,
#375, #376, #382, #383 and #384 the standalone items. The per-symbol mapping and the
milestone each blocks are in architecture.md's unsupported-surface manifest, and an
entry is deleted when its issue closes — the manifest is a burn-down list, not a
permanent allowance.

## Data lifecycle

`RetentionClass` is a named policy attached to a Job (`results_ttl`, `logs_ttl`,
`artifacts_ttl`, `is_default`). The **gc** worker sweeps expired artifacts; nothing
else in the system deletes them, so there is one place to look when something
disappeared and one place to change when it should not have.

Independent floors apply to records that exist for accountability rather than
convenience: `AuditLog` and `InventoryEvent` have their own minimum retention and are
not governed by a Job's class. `IdempotencyRecord` has its own TTL for a different
reason — it bounds a table that would otherwise grow with every mutating request, and
its length is a real trade: too short and a slow client retry creates a duplicate, too
long and the table grows without benefit. It defaults to hours rather than minutes,
because provisioning is slow. A `ProvisioningJob` row is **exempt while the system it
created still exists**, because ownership correlation depends on it (ADR 0002) —
garbage-collecting it would turn a recoverable unstamped LPAR into an orphan.

Logs are addressed by opaque `log_id` and resolved server-side (ADR 0022). The MVP
backend is the local filesystem; object storage is a later backend change with no
client-visible or schema effect. Retention is what keeps the filesystem backend from
growing without bound, which is the only thing making it viable at all.

## Recovery

Two distinct failures, one rule.

**Worker crash.** Non-terminal rows are left behind. Every backend-mutating step
declares a verification predicate — a cheap probe answering "did this already take
effect?" — and the startup sweep evaluates it before acting, re-driving only steps
proven not to have landed and failing the rest by deadline (ADR 0024).

**Restore from backup.** The same rule with a wider blast radius. A restored database
is stale against real hardware: LPARs it believes exist may have been deleted, systems
it believes are free may be reserved, addresses it believes are allocated may have been
handed to someone else. A restore therefore **quarantines every non-terminal
provisioning job and runs a full reconcile pass before resuming anything**. Re-driving
a job that already completed is how a crash becomes two LPARs, or how a delete removes
a system that has since been given to someone else.

Backup/restore is exercised as an M7 exit criterion with an in-flight provisioning job
present — not as a documented procedure nobody has run.

## Observability

The top support question will be "why is my request still pending", and it is
answerable from the API rather than from log archaeology: the blocker report
(scheduling.md) names the failed predicate, and `queued-for-runner` is a distinct
state with its own blocker.

Conventions:

- **Structured JSON logs** with a correlation id threaded from the originating request
  through every worker step, provider call and command-queue row it spawns. A
  provisioning job is a multi-hour, multi-worker story and it needs one identifier.
- **A fixed metric set**: queue depth by state, candidate-set size, per-step
  durations, provider call latency and error rate by backend, address-pool utilisation
  by prefix, runner-slot utilisation by zone, reconciler lag.
- **A blocker-report endpoint** so a pending request explains itself to a client
  without an operator reading logs.

Distributed tracing is deliberately out of MVP: correlation ids in structured logs
answer the same question at a fraction of the operational cost, and tracing can be
added later without changing what is instrumented.
