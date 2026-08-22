# 0023 — Define retention as named classes swept by a gc worker

## Status

Accepted (2026-08-22)

## Context

`Job` carried a "retention policy" field with no semantics attached — nothing said
what it retained, for how long, or what deleted anything when it expired. No worker
owned deletion, and none of the other growing tables were mentioned at all: result
rows, log bytes on the local filesystem, `AuditLog`, `InventoryEvent`.

For an MVP whose log backend is a local filesystem, unbounded growth is not a
theoretical concern; it is the thing that takes the service down first.

Retention also collides with correctness in one specific place. `ProvisioningJob` rows
carry the `hmc_uuid` that makes an unstamped LPAR recoverable (ADR 0002). A naive
"delete jobs older than N days" sweep would convert recoverable partitions into
permanent orphans consuming CEC capacity — the exact leak that ADR was written to
close.

## Decision

`RetentionClass` is a named policy — `results_ttl`, `logs_ttl`, `artifacts_ttl`,
`is_default` — attached to a Job. The **gc** worker sweeps expired artifacts, and
nothing else in the system deletes them.

Two carve-outs:

- `AuditLog` and `InventoryEvent` have **independent floors** and are not governed by
  a Job's class. They exist for accountability, and letting a job owner shorten their
  own audit trail by choosing a retention class would defeat the purpose.
- A `ProvisioningJob` row is **exempt while the system it created still exists**.

## Consequences

`Job.retention_policy` becomes meaningful. Operators get a small vocabulary — a
long-lived class for release testing, a short one for CI churn — rather than one global
number.

Concentrating deletion in one worker means there is one place to look when something
vanished and one place to change when it should not have. Deletion scattered across
request handlers is how data disappears unaccountably.

The `ProvisioningJob` exemption couples retention to ownership correlation. It must be
tested directly — a long-lived pooled system whose provisioning job is older than any
retention window is exactly the case a naive sweep breaks, and it will not show up in
a short test run.

Classes are configuration, so a misconfigured short TTL destroys results. Sweeps are
audit-logged, and `is_default` exists so nobody has to choose per job.

## Considered & rejected

- **One global retention period.** judgment: forces the same window on a six-month
  release archive and a CI job that runs hourly. Either the archive is deleted or the
  churn is kept.
- **Retain everything; let operators clean up manually.** judgment: the current
  behaviour by omission, and it fails first on the local-filesystem log backend, which
  is the MVP default.
- **Let each Job carry raw TTL numbers instead of a named class.** judgment: no shared
  vocabulary, no way to change a policy across existing jobs, and every submitter
  inventing their own numbers.
- **Govern `AuditLog` by the same class as results.** judgment: would let a job owner
  shorten the retention of the record of what they did, which is precisely backwards
  for an audit trail.
- **Cascade-delete provisioning jobs with their Job.** judgment: this is the
  orphan-leak bug wearing a database feature. The exemption exists because the row
  outlives the job that created it in usefulness.
