# 0010 — Treat zone access as a gate, not a grant

## Status

Accepted (2026-08-22)

## Context

Zones are an access and tenancy boundary as well as a network one (ADR 0005), so zone
membership has to participate in authorization. The question is *how*, and the
existing model makes the answer non-obvious.

D9 settled that the effective access policy is the system's own policy **unioned**
with the policies of every pool containing the system. That was a deliberate widening
relative to Beaker's single-active-policy model, and it was accepted knowingly: adding
a principal to any pool grants them access to every system in every pool that shares
that principal.

Adding zone as another union term would compound that widening in the wrong direction
— zone membership would *grant* access to systems rather than bound it, and a
principal added to a broad zone would inherit access across everything in it. That is
the opposite of what a tenancy boundary is for.

## Decision

Zone access **intersects**; it does not union. Reserving or provisioning in a zone
requires zone permission **and** a system-level or pool-level grant. Holding zone
permission alone grants nothing; holding a system grant without zone permission
reaches nothing.

Zone permission is checked as part of the zone candidate predicate, which runs first
because it is the cheapest and most selective (scheduling.md).

## Consequences

Zone becomes the one place in the model where access can be *narrowed*, which is what
makes it usable as a tenancy boundary and a partial counterweight to D9's widening. A
principal over-granted through pool membership is still confined to the zones they can
enter.

The composition rule is now genuinely mixed — union across systems and pools,
intersection with zone — and that is a thing an implementer can get wrong in a way
that fails open. The permission engine needs a single function that expresses both,
with tests that specifically cover a principal holding a pool grant in a zone they
cannot enter, and the agent-parity matrix must exercise the same case.

Removing a principal from a zone revokes broadly and instantly, which is the intended
power and also a way to cut off more access than intended. Zone membership changes
deserve the same audit weight as policy edits.

## Considered & rejected

- **Union zone policy with system and pool policy, matching D9.** judgment:
  consistency with D9 is the argument for it, and it is not enough. D9's widening was
  accepted for pools, whose purpose is sharing; zones exist to separate. A union would
  make the tenancy boundary decorative — every zone member would gain access to every
  system in the zone regardless of system policy.
- **Make zone the only check and drop system-level policy inside a zone.** judgment:
  collapses per-system and per-pool policy wherever zones are in use, discarding loans,
  per-system grants and the pool model that D1–D9 already settled.
- **Model zone membership as a pool.** judgment: pools union by construction (D9), so
  this is the first alternative wearing a different name. It would also conflate an
  ad-hoc sharing group with a physical and network boundary that other parts of the
  system key on.
- **Enforce zone access at provision time instead of candidate time.** judgment: the
  request would match systems the caller may not reach, producing a placement that is
  then refused — a confusing failure, and one that leaks the existence and shape of
  systems in zones the caller cannot enter.
