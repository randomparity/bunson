# Scheduling

Two-phase matching, adopted from Beaker because it scales and makes
system-release cheap:

1. **Forward**: when a request/recipe enters `pending`, compute its candidate
   set (systems that *could* satisfy it) and persist it in a join table.
2. **Reverse**: when a system becomes free (`release`, deprovision completion,
   reconciler discovering freed capacity), find pending requests whose
   candidate set contains it.

Both directions are cheap SQL against persisted candidate sets; the scheduler
worker wakes on either event.

## Candidate computation

A system is a candidate for `spec` iff all hold:

1. **Zone**: the system's zone satisfies the spec's zone constraint, the caller
   holds zone permission (a gate, not a grant — see networking.md), and the
   zone's backend is reachable. Cheap and highly selective, so it runs first.
   A multi-recipe RecipeSet must resolve to one zone; cross-zone placement is
   refused here rather than discovered at provision time.
2. **Policy**: caller has `reserve` on the system via effective access policy;
   not loaned to someone else; status `automated`.
3. **Arch/kind**: arch matches; LPAR specs match LPAR-capable CECs; physical
   specs match `kind=physical` systems.
4. **Static shape** (persistent pooled LPARs & x86): current CPU/MEM/disk/NIC
   ≥ spec minima (persistent LPARs may be reshaped up to CEC capacity — see
   below).
5. **Dynamic shape** (ephemeral LPARs / new persistent ones): the **CEC** is
   the real candidate — shared-pool available proc units, available dedicated
   cores, available memory, unassigned SR-IOV ports with matching VLAN reach,
   free VIOS storage pool space, free dedicated PCIe slots. Candidate rows
   therefore point at either a LogicalSystem or a CEC+placement plan.
   Authorization for CEC candidates uses the backend/pool-scoped `provision`
   grant (see api-and-agents.md, Authorization) — creating a system consumes
   CEC capacity, so it is gated like a reservation on that pool/backend, not
   left to quota alone.
6. **Address availability**: the zone's IPAM provider can supply an address on
   every `Network` the spec's nics resolve to. In `pool` mode this is a SQL
   count of pool ranges minus live allocations, so candidate queries stay in
   SQL. In `external-dhcp` mode it is an operator-declared capacity hint. In
   `netbox` mode it reads Bunson's **cached** view — never a synchronous NetBox
   call, or a NetBox outage would stall scheduling for every zone. Truth is
   re-established at allocation time inside the provisioning job, exactly as
   `can_satisfy` re-establishes CEC capacity truth.
7. **Install feasibility**: an Image exists for the requested arch with a
   method the backend supports (NIM or ISO on ppc64le; PXE on x86); the zone
   can serve it (NIM master reachable from the target network; ISO in the HMC
   media library or uploadable); and the zone's addressing mode is compatible
   with the install method per the matrix in networking.md — NIM needs a static
   address known before the job is submitted, and PXE needs DHCP for the boot
   phase whatever the post-install mode.

Candidate sets refresh on any event that can change candidacy, each
dirty-flagging the affected pending requests: reconciler capacity changes
(the CEC's and neighbors' requests), access-policy or pool-policy edits,
loan grants/releases, system status flips (manual/broken), image
registrations (requests matching that arch/method), newly registered
systems/backends entering inventory (reverse-matched against pending
requests), address-pool exhaustion and replenishment (a released allocation
reverse-matches exactly as a released system does), zone/network/prefix
registration and edits, and IPAM provider reachability flips. Regardless of cached candidacy, placement re-validates effective
policy at match time — a stale candidate set can narrow scheduling but never
authorize an ineligible match.

## Placement selection

When several candidates exist, order by:

1. Caller's own currently-held/pooled systems first (Beaker's scheduler_ordering).
2. Zone locality: prefer the zone where the caller already holds systems. A
   RecipeSet's zone is chosen once for the whole set, before per-recipe
   placement, since a cross-zone set is refused anyway.
3. Persistent reuse before fresh creation (avoid fragmentation: re-shaping a
   stopped persistent LPAR via DLPAR/profile edit is cheaper than create+delete).
4. Packing heuristic for ephemeral creation: prefer the fullest CEC that still
   fits (best-fit) to keep emptier CECs available for large requests.
5. Address scarcity: prefer the network with more free addresses, so a scarce
   provisioning network is not drained by requests that could have used another.
   This pulls opposite to the CEC packing heuristic above, which is correct —
   CEC capacity is reclaimed by deleting an LPAR, but address capacity can be
   reclaimed by a lease expiry that lags.
6. Anti-affinity: recipes in one RecipeSet never share a CEC unless the spec's
   `affinity_group` opts in. Single-CEC labs: multi-host RecipeSets must set
   `affinity_group` to be schedulable at all (M5's two-host exit uses this).

Placement produces a concrete plan (CEC, CPU mode/units, MEM, port assignments)
which is validated by `BackendProvider.can_satisfy` immediately before
provisioning (capacity races between scheduler decision and HMC state are
closed by the provider check + provisioning retry).

**Reservation handover for pooled systems.** Release-to-pool rewrites the
system's AccessPolicy to the pool-marker state (creator grants dropped; pool
policy governs via D9) and stamps the pool marker, but defers agent-
credential revocation to handover: when a pooled system matches, Bunson
mints a single-use per-reservation handover token and marks it
pending; the agent — still holding its pre-release credential — polls the
pending-handover endpoint during the idle window, presents the token, and
receives a new system-bound credential in exchange (the old credential is
revoked at that exchange). The agent then re-fetches the new
principal's per-reservation SSH keys and seed data from Bunson's asset
endpoint. The idle-in-pool window is bounded: the watchdog revokes a
still-unexchanged agent credential (per-pool config, default 7 days) after
release, so no released tenant retains access indefinitely; a match after
expiry falls back to full reprovisioning. A token never collected, or a
failed, refused, or unreachable handover, also falls back to full
reprovisioning. This is what makes persistent reuse compatible with
runner-mode SSH access without leaking one tenant's secrets — or access —
to the next.

Trust boundary: credential-clean reuse assumes the previous tenant did not
compromise the system's OS or agent, which is not enforceable without hardware
attestation. That boundary, its bounded exposure, and the
`reuse_policy: reprovision-always` escape for pools serving mutually distrustful
tenants are stated normatively in [security.md](security.md).

## Multi-host RecipeSets

RecipeSet stays `queued` until every recipe has a placement ("not enough
systems" reporting like Beaker). Partial failure on provision rolls back all
already-provisioned siblings of the set.

## Fairness & quotas

- Per-principal concurrent-system quota and per-group reservation-hour quotas,
  enforced at scheduling time (not request time) so queuing order is
  preserved.
- FIFO by request age within a permission class; no preemption in MVP
  (preemption of lower-priority reservations is post-MVP).

## Release mechanics

On reservation end (watchdog expiry, explicit release, recipe finish):

1. Apply `ReleaseAction`: `power_off` | `leave_on` | `reprovision`
   (reprovision = re-run install with a default image before returning to pool).
2. Ephemeral LPAR → deprovision pipeline (deactivate → delete → capacity back
   under CEC). Persistent → mark idle, return to pool.
3. Address handling depends on which branch step 2 took, and the distinction is
   load-bearing:
   - **Deprovisioned (ephemeral, or persistent under `reprovision`)** — release
     the allocation and tear down Bunson-managed DNS records (records merely
     observed are left alone). In `netbox` and `pool` modes the address returns
     immediately; in `external-dhcp` mode release is a lease expiry, so the
     reverse-match must not assume the address is available yet.
   - **Returned to pool, still running** — the allocation **stays `bound` and
     the DNS record stands**. A pooled system keeps its address across
     reservations. Releasing it here would strand the agent that must poll the
     pending-handover endpoint during the idle window, forcing every reuse into
     the reprovisioning fallback and defeating handover entirely.

   The address is released when the system is destroyed or reinstalled, not
   when a reservation ends.
4. Executor fires the reverse-match pass.

## Deadlock/timeout rules

Requests carry `max_wait`; exceeding it fails the request with the best
matching-blocker report — generated from the candidate-set diff, not a generic
timeout string. Each failed predicate produces its own class, so the report
names the actual obstruction:

- "no CEC has 2 free SR-IOV ports on network prov-42"
- "no free address on network prov-42 in zone lab-a (0 of 254 free)"
- "image RHEL9-nim requires a static address; zone lab-b is external-dhcp"
- "caller holds no reserve permission in zone lab-c"

This is the mechanism that answers "why is my request still pending", which is
the question operators will ask most.
