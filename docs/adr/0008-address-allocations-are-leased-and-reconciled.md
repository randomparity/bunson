# 0008 — Lease and reconcile address allocations rather than acquiring them outright

## Status

Accepted (2026-08-22)

## Context

Address acquisition sits inside a multi-step provisioning pipeline that can fail or
crash at any step. Every other backend-mutating step in that pipeline records an undo
hint at entry and is compensated on failure; an address taken without that treatment
would leak on every failed provision, silently, until the prefix filled up.

Two further facts shape the decision. Candidate computation needs to know whether
addresses are available, and it runs constantly against every pending request — so it
cannot make a synchronous call to an external IPAM service without making that service
a single point of failure for all scheduling, including for zones that do not use it.
And release is not uniformly synchronous: in `external-dhcp` mode an address comes
back when a lease expires, not when Bunson says so.

## Decision

An `AddressAllocation` row is created before the address is used, carries the
`provisioning_job_id` that requested it, and **is** the undo hint for its step.
States: `leased` (acquired, not in use), `bound` (in use by a live system),
`releasing`, `orphaned`.

An orphan sweep reclaims leases whose job died without compensating. IPAM drift — an
address Bunson believes it holds that the provider reports free, or the reverse — is
recorded as an `InventoryEvent`, the same mechanism that reports HMC drift.

**Candidate computation reads a cache; allocation reads the provider.** Availability
is a cached figure used to narrow candidates; truth is re-established at allocation
time inside the provisioning job, exactly as `can_satisfy` re-establishes CEC capacity
after the scheduler has chosen a placement. A stale cache can cost a retry; it can
never hand out an address that is already taken.

Release in `netbox` and `pool` modes returns the address immediately. In
`external-dhcp` mode it is a lease expiry, and the reverse-match must not assume the
address is available yet.

## Consequences

Address leaks become recoverable rather than permanent, and visible rather than
silent. The cost is a reconciliation loop and a state machine for something that looks
at first like a single API call.

The cache-then-verify split means scheduling survives a NetBox outage in a degraded
form — it can still match against the last known state and will discover the truth at
allocation. It also means a busy prefix produces occasional allocation-time retries,
which is the correct trade: a retry is cheap, and a scheduler that stalls globally
because one external service is down is not.

Modelling `external-dhcp` release as an expiry rather than an event keeps the
scheduler honest about a case that would otherwise produce intermittent, unexplainable
allocation failures right after a release.

## Considered & rejected

- **Acquire the address at install time and forget it.** judgment: makes every failed
  or crashed provision leak an address permanently. The leak is invisible until the
  prefix is exhausted, at which point there is no record of which allocations are real.
- **Query the IPAM provider synchronously during candidate computation.** judgment: a
  NetBox outage would stall scheduling for every zone, including those that use `pool`
  or `external-dhcp` mode and have no dependency on it. The blast radius is wrong by an
  order of magnitude relative to the accuracy gained, especially since allocation-time
  verification recovers the accuracy anyway.
- **Take a Bunson-side lock around allocation to prevent double-assignment.** verified:
  NetBox's `POST /api/ipam/prefixes/{id}/available-ips/` picks and creates the next free
  address in one atomic server-side operation, so concurrent jobs cannot receive the
  same address and a Bunson lock would add contention while protecting nothing. `pool`
  mode gets the same property from a unique constraint on the allocation row.
- **Treat all release as synchronous and let `external-dhcp` be approximately right.**
  judgment: produces a class of failure that reproduces only under timing and would be
  debugged repeatedly. One sentence in the release path is cheaper than that.
