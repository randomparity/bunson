# 0026 — Answer "why is my request still pending" from the API, not the logs

## Status

Accepted (2026-08-22)

## Context

The architecture is a set of workers passing state through Postgres. A single user
action — `bunson request create` — becomes a candidate computation, a placement, a
provisioning job with a dozen steps, a series of command-queue rows, an install that
runs for an hour, and an agent callback. Each stage is a different worker, and none of
them shares a call stack with the request that started it.

That shape makes one question both the most common and the hardest to answer: *why is
my request still pending?* The honest answers are numerous — no candidate matched, a
quota is exhausted, no address is free, no runner serves the zone, the image is
incompatible with the zone's addressing mode, a provisioning step is retrying — and
they are distributed across as many workers.

Nothing in the design said how any of it would be observed. The default outcome is
that the answer lives in log archaeology performed by whoever knows the codebase best.

## Decision

Three conventions.

**Structured JSON logs with a correlation id**, threaded from the originating request
through every worker step, provider call and command-queue row it spawns. A
provisioning job is a multi-hour, multi-worker story and needs one identifier to read
it as one.

**A fixed metric set**, decided once rather than accreted: queue depth by state,
candidate-set size, per-step durations, provider call latency and error rate by
backend, address-pool utilisation by prefix, runner-slot utilisation by zone,
reconciler lag.

**A blocker-report endpoint**, so a pending request explains itself to a client. This
is the one that matters: the scheduler already computes the failed predicate to decide
non-candidacy (scheduling.md), so the information exists and only needs to be
surfaced. It reaches the CLI and MCP tools, which means an agent can diagnose its own
stuck request without a human reading logs.

Distributed tracing is deliberately out of MVP.

## Consequences

The most common support question is answerable by the person asking it, through the
same API surface they used to submit. That is worth more than any dashboard.

A fixed metric set decided up front avoids the usual outcome where metrics are added
during incidents and nobody removes them. It will be incomplete; adding to a
deliberate list is easier than pruning an accidental one.

Correlation ids must be threaded through the worker boundaries explicitly — the ids
live on rows, since the workers do not share a call stack. This has to be built in as
the workers are written, not added afterwards, which is why it is decided now rather
than in the hardening milestone.

Skipping tracing means cross-worker latency analysis is manual. Correlation ids in
structured logs answer the same questions at a fraction of the operational cost, and
tracing can be added later without changing what is instrumented — the span boundaries
are the same worker steps.

## Considered & rejected

- **OpenTelemetry tracing in MVP.** judgment: the right long-term answer and it needs
  a collector, a backend and retention, plus instrumentation on every worker boundary,
  to answer questions that correlation ids already answer for a single-process
  monolith. Deferred, not rejected on merit.
- **Rely on unstructured logs and let operators grep.** judgment: the do-nothing
  option. It makes the top support question require codebase knowledge, which does not
  scale past the people who wrote it.
- **Expose only metrics and let dashboards answer it.** judgment: dashboards answer
  "is the system healthy", not "why is *my* request pending". The second is a
  per-request question and belongs on the request.
- **Add the blocker endpoint in the hardening milestone.** judgment: the blocker
  computation is part of candidate evaluation and is cheapest to surface while that
  code is being written. Retrofitting means re-deriving why a request failed to match
  after the fact.
