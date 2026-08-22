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

1. **Policy**: caller has `reserve` on the system via effective access policy;
   not loaned to someone else; status `automated`.
2. **Arch/kind**: arch matches; LPAR specs match LPAR-capable CECs; physical
   specs match `kind=physical` systems.
3. **Static shape** (persistent pooled LPARs & x86): current CPU/MEM/disk/NIC
   ≥ spec minima (persistent LPARs may be reshaped up to CEC capacity — see
   below).
4. **Dynamic shape** (ephemeral LPARs / new persistent ones): the **CEC** is
   the real candidate — shared-pool available proc units, available dedicated
   cores, available memory, unassigned SR-IOV ports with matching VLAN reach,
   free VIOS storage pool space, free dedicated PCIe slots. Candidate rows
   therefore point at either a LogicalSystem or a CEC+placement plan.
   Authorization for CEC candidates uses the backend/pool-scoped `provision`
   grant (see api-and-agents.md, Authorization) — creating a system consumes
   CEC capacity, so it is gated like a reservation on that pool/backend, not
   left to quota alone.
5. **Install feasibility**: an Image exists for the requested arch with a
   method the backend supports (NIM or ISO on ppc64le; PXE on x86), and the
   site can serve it (NIM reachable from target network; ISO in HMC media
   library or uploadable).

Candidate sets refresh on any event that can change candidacy, each
dirty-flagging the affected pending requests: reconciler capacity changes
(the CEC's and neighbors' requests), access-policy or pool-policy edits,
loan grants/releases, system status flips (manual/broken), image
registrations (requests matching that arch/method), and newly registered
systems/backends entering inventory (reverse-matched against pending
requests). Regardless of cached candidacy, placement re-validates effective
policy at match time — a stale candidate set can narrow scheduling but never
authorize an ineligible match.

## Placement selection

When several candidates exist, order by:

1. Caller's own currently-held/pooled systems first (Beaker's scheduler_ordering).
2. Persistent reuse before fresh creation (avoid fragmentation: re-shaping a
   stopped persistent LPAR via DLPAR/profile edit is cheaper than create+delete).
3. Packing heuristic for ephemeral creation: prefer the fullest CEC that still
   fits (best-fit) to keep emptier CECs available for large requests.
4. Anti-affinity: recipes in one RecipeSet never share a CEC unless the spec's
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

Trust boundary: credential-clean reuse assumes the reserved system's OS and
agent were not compromised during the previous reservation. A tenant with
root can exfiltrate the agent's system-bound credential and use it to collect
a future handover exchange on this same system; credentials are worthless on
any other system, every such exchange is audit-logged, and the exposure is
bounded by the idle window — but it is not preventable without hardware
attestation, which is out of scope for MVP. Pools serving mutually distrustful
tenants should set `reuse_policy: reprovision-always` to skip handover
entirely; any compromise suspicion routes to the reprovisioning fallback.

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
3. Executor fires the reverse-match pass.

## Deadlock/timeout rules

Requests carry `max_wait`; exceeding it fails the request with the best
matching-blocker report (e.g. "no CEC has 2 free SR-IOV ports on VLAN 42") —
generated from the candidate-set diff, not a generic timeout string.
