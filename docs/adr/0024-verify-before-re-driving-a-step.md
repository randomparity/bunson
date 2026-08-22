# 0024 — Verify every backend-mutating step before re-driving it

## Status

Accepted (2026-08-22)

## Context

The failure model said a crashed worker leaves rows in non-terminal states and the
startup sweep "re-drives or fails them by deadline". Re-driving is the dangerous half.

Provisioning steps mutate real hardware. A worker that dies between calling
`create_and_stamp_lpar` and recording success leaves a row that looks unstarted and a
CEC that has a new partition on it. Re-driving creates a second. The mirror case is
worse: a crash mid-delete, re-driven after the system has been released and given to
someone else, deletes their machine.

Restore-from-backup is the same failure with a wider blast radius and was not
considered at all. A restored database is stale against hardware in every direction —
partitions it thinks exist were deleted, systems it thinks are free are reserved,
addresses it thinks it holds were handed out. Every non-terminal job in a restored
database is a re-drive waiting to happen, all at once.

## Decision

Every backend-mutating step declares a **verification predicate**: a cheap probe
answering "did this already take effect?" — does this LPAR UUID exist, is this address
allocated, is this media attached, is this mapping present. It is stored on the step
alongside its undo hint.

The startup sweep evaluates the predicate against the backend and **re-drives only
steps proven not to have landed**, failing the rest by deadline.

Restore-from-backup adds a phase: it **quarantines every non-terminal provisioning job
and runs a full reconcile pass before resuming anything**. `ProvisioningJob.epoch`
distinguishes a resumed generation.

This is exercised as an M7 exit criterion with an in-flight job present, not written
down as a procedure nobody has run.

## Consequences

Every step must be probeable, which constrains how steps are decomposed: a step whose
effect cannot be observed cannot be safely resumed and must either be made observable
or made genuinely idempotent. That is a useful constraint on the provisioner design
rather than an inconvenience, and it is easier to honour while the steps are being
written than afterwards.

Recovery costs a round of backend queries proportional to the number of interrupted
steps. Crashes are rare and duplicate hardware is expensive; the trade is not close.

The quarantine phase means a restore is not instant — the service comes up, reconciles,
and only then resumes provisioning. Stating that plainly is better than a fast restore
that quietly destroys something.

Predicates can be wrong, and a predicate that reports "already done" when it is not
leaves a half-finished system. That failure is bounded by the deadline and visible as a
failed job, where the alternative — silent duplicate creation or wrongful deletion — is
neither.

## Considered & rejected

- **Re-drive everything and rely on step idempotency.** judgment: requires every
  backend operation to be genuinely idempotent, which `create_lpar` and `delete_lpar`
  are not and cannot be made to be through an API that has no client-supplied
  idempotency token.
- **Fail every interrupted job and let an operator clean up.** judgment: safe and
  discards work that mostly succeeded, leaving orphaned partitions for a human to find
  — which is the same manual cleanup, just guaranteed instead of occasional.
- **Write an intent log before each call and trust it on recovery.** judgment: shrinks
  the window and does not close it. The crash can land between the log write and the
  call, or between the call and its acknowledgement; the log records what was intended,
  not what happened. The backend is the only authority on that.
- **Treat restore-from-backup as identical to a crash.** judgment: a crash leaves a
  database that was current a moment ago; a restore leaves one that was current
  whenever the backup was taken. The reconcile-first phase is the difference, and
  skipping it re-drives against a world that has moved on.
