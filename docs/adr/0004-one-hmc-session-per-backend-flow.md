# 0004 — Hold one HMC session per backend flow, bounded by a semaphore

## Status

Accepted (2026-08-22)

## Context

Bunson runs a reconciler, a provisioner and a command executor concurrently against
the same HMCs, so how it holds `HMCClient` instances is a throughput and correctness
question, not a detail.

Three properties of the upstream client decide it. Entering the async context
performs a full HMC Logon and leaving it a Logoff — roughly 745 ms round trip,
measured upstream. There is no connection pool or session cache. And a single client
is not safe to share across concurrent unrelated flows: it mutates its own transport
headers during logon and can replace the transport object entirely when it falls back
to the legacy port, so a second flow holding the same instance can have the transport
swapped underneath it.

Upstream has a fully specified session-reuse design — generations, leases, quarantine,
borrower drain — with no open implementation issue. It is a substantial piece of
concurrency work in exchange for that 745 ms.

A fourth property affects multi-backend correctness: `HMCConfig` is a
pydantic-settings model with an `HMC_*` environment prefix. Init arguments win, but
every field left unset falls back to the ambient process environment. Bunson stores
per-backend credentials in Postgres and will construct one config per HMC, so a stray
`HMC_HOST` or `HMC_SSH_KEY_FILE` in the operator's environment would silently
participate in every backend.

## Decision

One `HMCClient` per (backend, flow), inside `async with`. One long-lived session for
a whole reconciler pass rather than one per LPAR; a separate session per provisioning
job. A per-backend `asyncio.Semaphore` bounds concurrent sessions against the HMC's
`max web sessions` limit.

Long-running jobs are polled against an identifier persisted on `provisioning_job`,
never by holding an open client for the job's duration.

Every config is constructed with `verify_ssl=True` and with every credential field
passed explicitly. Bunson does not wait for upstream session reuse.

## Consequences

Session cost is paid per flow rather than per operation, which is where it is
tolerable: a reconciler pass amortises one logon across an entire estate, and a
provisioning job amortises one across a multi-step pipeline.

A semaphore bounds sessions *deterministically*, which a token cache does not —
upstream's own design concedes that a process-wide session count is not a fixed
constant under reuse. Bunson gets the property it actually needs (never exceed the
HMC's limit) without the machinery.

Polling from a persisted job identifier is what makes crash recovery real: an install
runs 30–90 minutes, and a worker restart mid-install must resume rather than orphan
the job. Holding the client open for the duration would make the documented
startup-sweep behaviour impossible.

Passing every credential field explicitly is slightly verbose and removes a
convenience that would otherwise be a multi-backend correctness bug.

## Considered & rejected

- **One client per operation.** verified: `client.py:139-144` documents one client per
  invocation as the library's own design assumption, and `__aenter__`/`__aexit__`
  (`client.py:165-194`) perform Logon and Logoff. Correct but wasteful at reconciler
  scale — a 200-LPAR sweep would pay 200 logons for work that one session covers.
- **One shared client per backend across all flows.** verified: `logon()` replaces
  `self._http` on the legacy-port fallback (`client.py:225-227`) and `_logon_once`
  mutates `self._http.headers` (`client.py:246`), so a concurrent flow can observe a
  swapped transport mid-request. The in-code comment at `client.py:139-144` says the
  same about the audit memento baked in at construction.
- **Wait for, or implement, upstream session reuse (hmc-mcp ADR 0028).** judgment: a
  large concurrency feature with no open issue, for a 745 ms saving that a per-flow
  session already amortises away. The one piece worth pulling forward is Logoff
  response validation, which that ADR requires and which protects this very pattern
  from leaking sessions silently — requested upstream as a small standalone fix.
- **Leave `verify_ssl` at the library default.** verified: `config.py:131` declares
  `verify_ssl: bool = Field(default=False, …)`. Unacceptable for a long-lived server
  sending HMC credentials, and the warning it emits is a `UserWarning` shown once per
  process into a channel a server operator does not read.
