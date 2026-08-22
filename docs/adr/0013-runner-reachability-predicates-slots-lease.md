# 0013 — Make runner reachability a candidate predicate and runner slots a lease

## Status

Accepted (2026-08-22)

## Context

With runner hosts as registered resources (ADR 0012), runner capacity becomes
something the scheduler has to reason about. There are two distinct questions and they
want different answers:

- *Can any runner reach this system at all?* A property of the zone and the runner
  registry. If no enabled runner serves the candidate's zone, the recipe can never run
  there no matter how long it waits.
- *Is a runner slot free right now?* A property of current load, which changes by the
  second.

Treating both as candidate predicates is the obvious move and it is wrong. Candidate
sets feed the `max_wait` deadlock rule: a request whose candidate set is empty
eventually fails with a blocker report. If slot availability gated candidacy, a
momentarily saturated runner pool would empty the candidate set and start failing
requests that simply needed to wait ninety seconds.

## Decision

**Reachability is a candidate predicate.** At least one `enabled` runner host must
serve the candidate system's zone. This is stable, cheap, and correctly makes a
runner-less zone unschedulable for runner-mode recipes with a blocker report saying so.

**Slot availability is a dispatch-time lease.** The recipe is placed and the system
provisioned; the executor then acquires a `RunnerLease` before dispatch, with a
partial unique index enforcing the host's concurrency cap and
`SELECT ... FOR UPDATE SKIP LOCKED` matching every other queue in the system. A recipe
waiting for a slot sits in a distinct `queued-for-runner` state with its own blocker
string.

A per-principal runner-slot cap is enforced at lease acquisition, so one large
RecipeSet cannot monopolise a pool — the same "enforce at scheduling time, not request
time" principle as the existing quotas.

The queue is bounded: a configurable maximum wait, after which the recipe aborts and
the system is released.

## Consequences

**A provisioned system can idle while its recipe waits for a runner.** This is the
real cost and it is accepted deliberately — the alternative is failing requests that
only needed to queue. The bounded maximum wait keeps the waste finite, and per-zone
runner-saturation metrics are what tell an operator to add a runner.

`queued-for-runner` is a new recipe state with its own blocker, which the
blocker-report machinery already accommodates. Without a distinct state the condition
would be invisible and would read as a hung recipe.

Two capacity concepts now behave differently — CEC capacity gates candidacy, runner
capacity does not — which is a genuine inconsistency in the mental model. It is
justified by their different volatility: CEC capacity changes when a system is created
or deleted, runner slots change every time a recipe starts or finishes.

## Considered & rejected

- **Make slot availability a candidate predicate too.** judgment: consistent with how
  CEC capacity is treated, and it turns a transient queue into a request failure via
  `max_wait`. The consistency is not worth failing requests that would have succeeded
  a minute later.
- **Lease the runner slot before provisioning the system.** judgment: holds a scarce
  runner idle through the whole provisioning pipeline — up to 90 minutes for a NIM
  install — to avoid a wait that is usually seconds. It converts occasional system idle
  time into guaranteed runner idle time, on the more contended resource.
- **Let recipes queue for a runner indefinitely.** judgment: a misconfigured or
  permanently-down runner pool would silently accumulate provisioned, idle, reserved
  systems. The bounded wait turns that into a visible failure.
- **Run one recipe per runner host with no concurrency cap field.** judgment: wastes
  capable hardware, and the cap costs one integer and one index.
