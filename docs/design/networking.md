# Networking, Zones, and Addressing

Normative home for zones, address management, DNS, and boot-network ownership.
Other documents describe mechanisms that use these definitions; this one defines
them.

## Zones

A **Zone** is the unit of network and hardware heterogeneity (ADR 0005). A `Site` is an
organisational grouping above it (a lab, a building); a zone is where the facts that
change provisioning actually live. A site contains many zones, and a zone may span
sites where a stretched L2 domain does.

A zone is four boundaries at once, and it is worth being explicit that they coincide
by design rather than by accident:

- **Network** — the zone scopes which VLANs and prefixes exist. Two zones may reuse
  the same VLAN ID for entirely different networks, so a bare VLAN number is never a
  global identifier in Bunson. A nic constraint resolves to a `Network` within a zone.
- **Isolation** — a zone may have its own management network, and the control plane
  may not reach every zone directly. Backends, runner hosts, IPAM providers, and asset
  reachability are therefore all per-zone facts, not global ones.
- **Physical** — a zone groups hardware for capacity reporting. It does not replace
  per-CEC anti-affinity, which stays where it is.
- **Access/tenancy** — zones map to teams and programs.

**Zone access is a gate, not a grant** (ADR 0010). Reserving or provisioning in a zone
requires zone permission *and* a system-level or pool-level grant. This deliberately
differs from D9, which *unions* system and pool policies: another union term would
widen access further, whereas an intersection is what lets a zone act as a tenancy
boundary at all.

Each zone declares `kind`:

- `dedicated` — Bunson is the only controller on these segments.
- `shared` — other infrastructure controls parts of the segment. Bunson may not run
  proxyDHCP here, and the coexistence rules below apply.

Cross-zone placement of a single RecipeSet is out of scope for MVP: the scheduler
refuses it at candidate time rather than discovering it at provision time.

## Addressing modes

Every zone declares one `addressing_mode`. This is what supplies the client IP,
gateway, netmask and hostname that both install paths require.

| Mode | Who owns allocation | Who owns DNS | Notes |
|---|---|---|---|
| `netbox` | NetBox | NetBox | The default where NetBox covers the zone; see below |
| `pool` | Bunson (`AddressPool` rows) | Bunson via a configured DNS hook | For zones NetBox does not cover |
| `external-dhcp` | Lab DHCP | Lab DNS | Bunson records observed addresses; it does not choose them |

The provider seam mirrors `BackendProvider`: one `IpamProvider` per zone,
`acquire`/`release`/`available`, with three implementations. Nothing outside the
provider branches on addressing mode.

### NetBox mode

NetBox is the system of record for prefixes, VLAN topology, allocations, and DNS
names. Bunson allocates with `POST /api/ipam/prefixes/{id}/available-ips/`, which
picks and creates the next free address in one atomic server-side operation — so two
concurrent provisioning jobs cannot be handed the same address, and Bunson needs no
allocation lock of its own. The DNS name rides on the allocation record's `dns_name`
field, which is what makes DNS a property of the allocation rather than a second
thing to keep in step.

Bunson holds a **cache** of NetBox state, refreshed by the reconciler, and treats it
as advisory: it is read during candidate computation and never trusted at allocation
time. Bunson talks to NetBox over its REST API with an async HTTP client; the official
Python SDK is synchronous and has no place in the worker loops.

### The scheduling rule that matters

**Candidate computation reads the cache; allocation reads NetBox.** A synchronous
NetBox call inside candidate computation would mean a NetBox outage stalls all
scheduling, including for zones that do not use NetBox. Instead, address availability
is a cached figure used to narrow candidates, and truth is re-established at
allocation time inside the provisioning job — exactly as `can_satisfy` re-establishes
CEC capacity truth after the scheduler has chosen a placement. A stale cache can
therefore cost a retry; it can never hand out an address that is already taken.

## Addressing mode × install method

Install methods have hard addressing requirements, and a mismatch is unschedulable.
The matrix is declared and enforced as a candidate predicate (ADR 0009), so the
failure is a request-time blocker report rather than a two-hour install timeout with
no console to explain it.

| Install method | Requires | Consequence |
|---|---|---|
| NIM (ppc64le) | A static client IP known **before** the job is submitted | Infeasible in an `external-dhcp` zone unless that zone can create DHCP reservations Bunson can drive |
| ISO + cloud-init (ppc64le) | An address at seed-generation time, or DHCP | Works in all three modes |
| PXE (x86) | DHCP for the boot phase, whatever the post-install mode | A `pool`-mode zone needs either lab DHCP pointing at Bunson's TFTP root or Bunson-managed proxyDHCP; without one, netboot never starts |

The PXE row is the constraint the deployment requirements already half-stated; here it
is a schedulable fact.

## Address lifecycle

Allocations are **leased and reconciled, never fire-and-forget** (ADR 0008). An
`AddressAllocation` row is created before the address is used, carries the
`provisioning_job_id` that requested it, and is the undo hint for that provisioning
step — so a failed or crashed job releases its address by the same compensation
mechanism as every other step.

States: `leased` (acquired, not yet in use), `bound` (in use by a live system),
`releasing`, `orphaned`. An orphan sweep reclaims leases whose job died without
compensating, and reports IPAM drift — an address Bunson believes it holds that the
provider says is free, or vice versa — as an `InventoryEvent`, the same way HMC drift
is reported.

**An address is released when its system is destroyed or reinstalled, not when a
reservation ends.** A persistent system returned to a pool stays running and keeps its
allocation `bound` — its agent has to remain reachable to poll for a handover during
the idle window, and taking its address away would force every reuse into the
reprovisioning fallback (scheduling.md, Release mechanics).

Release itself is not uniformly synchronous. In `netbox` and `pool` modes the address
returns immediately and reverse-matching may assume it is available. In
`external-dhcp` mode release is a lease expiry, so the address is not immediately
re-allocatable and the scheduler must not assume otherwise.

## DNS

DNS is written by whoever owns allocation: NetBox in `netbox` mode, a configured hook
in `pool` mode, and nobody in `external-dhcp` mode. Bunson never runs a DNS server.
Records Bunson created are torn down at release; records it merely observed are left
alone. `DnsRecord.managed_by` is what distinguishes the two, and it exists so a
release can never delete something Bunson did not create.

## Boot networks and coexistence

Netboot requires that something points booting machines at Bunson's TFTP root — either
the lab's existing DHCP setting `next-server`/`filename`, or Bunson-managed proxyDHCP
on that segment. Ownership is a per-zone decision recorded in zone config. Without one
of them, netboot silently never starts.

On a `shared` zone another controller may be serving the same segment, which is the
PXE analogue of the shared-HMC problem that ownership stamping solves. The rules
(recorded with the security change set):

- Bunson serves boot configuration **only for MACs in its own inventory**, never a
  wildcard default entry.
- Bunson refuses to power an IPMI target absent from its inventory.
- A `shared` zone forbids Bunson-managed proxyDHCP outright — two DHCP responders on
  one segment is a race whose loser is whichever machine booted at the wrong moment.

## Where this shows up elsewhere

- **data-model.md** — `Zone`, `Network`, `Prefix`, `AddressPool`, `AddressAllocation`,
  `DnsRecord` entities and their fields.
- **scheduling.md** — zone and address-availability predicates, the compatibility
  matrix as install feasibility, zone locality and address scarcity in placement
  ordering, and the blocker reports these produce.
- **provisioning.md** — address acquisition as a provisioning step with a compensating
  release, and NIM/PXE/cloud-init consumption of the allocated address.
