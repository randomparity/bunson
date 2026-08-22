# 0002 — Establish LPAR ownership by stamp or provisioning-job correlation

## Status

Accepted (2026-08-22)

## Context

Bunson shares an HMC with other hmc-mcp-based automation, so it stamps every LPAR it
creates with an ownership token in the HMC description
(`[hmc-mcp owner:bunson created:YYYY-MM-DD] bunson:<job-id>:<principal>`). The
leading token parses under hmc-mcp's ownership regex, which is what makes other
consumers refuse to mutate Bunson's partitions.

Three facts about that mechanism were verified against the hmc-mcp source and none
of them were reflected in Bunson's design:

1. Stamping is **best-effort**. `stamp_lpar_ownership` catches `HMCCLIError`,
   `OSError` and `ValueError` and returns `None`, reporting the outcome on the
   creation result rather than raising. So a created LPAR can carry a full token, a
   bare token (the appended-suffix write was interrupted), or **no token at all**.
   The design contemplated only the first two.
2. The guard compares the token's owner against the **caller's own configured
   `agent_id`**. A per-principal owner would make Bunson's guard reject Bunson's own
   partitions.
3. The description is read over SSH, one LPAR per `lssyscfg --filter` call, and
   hmc-mcp opens a fresh SSH connection per call. Reading ownership across an estate
   is therefore one HMC login per LPAR per reconciler sweep.

Under the design's original rule — unstamped means foreign, foreign is never
scheduled and never mutated — case 1 produces a real LPAR consuming real CEC capacity
that Bunson will never schedule and never reclaim. A silent, permanent capacity leak
that grows with every interrupted stamp.

## Decision

An LPAR is Bunson-owned if its description carries the `[hmc-mcp owner:bunson …]`
token **or** its `hmc_uuid` matches a `ProvisioningJob` row. Bunson records the UUID
at create time specifically so an unstamped partition stays recoverable.

The provision path checks the creation result's stamp flag and re-stamps immediately
rather than deferring to a sweep. The startup sweep completes or re-stamps any
UUID-correlated partition found bare or unstamped. An unstamped LPAR with no matching
provisioning job remains `foreign` — tracked, unschedulable, never mutated — until an
admin claims it.

The stamp owner is the constant `bunson`. The requesting principal rides in the
trailing `bunson:<job-id>:<principal>` field, which is outside the regex the guard
reads.

The reconciler reads descriptions in bulk: one
`lssyscfg -r lpar -m <system> -F name,description` per CEC per pass, cached in
Postgres, with ownership re-verified over SSH only immediately before a mutation.

## Consequences

Ownership no longer depends on a write that is allowed to fail, which is what closes
the capacity leak. The cost is that `ProvisioningJob` rows become load-bearing for
ownership and cannot be garbage-collected while the system they created exists — a
constraint the retention design must honour.

Bulk reads bound reconciler cost at one SSH login per CEC rather than per LPAR. The
cached stamp is a cache, so the pre-mutation re-verification is not optional.

Pinning the owner to a constant means the HMC-level guard cannot distinguish Bunson
principals from one another. That is correct: the guard's job is to keep *other
automation* out, and inter-principal authorization is Bunson's own permission engine,
which has far more context than a description string.

## Considered & rejected

- **Treat a missing stamp as a failed create and delete the LPAR.** judgment: the
  partition may already be installing, and deleting on the strength of a failed
  cosmetic write is a worse outcome than tracking it. Correlation recovers the same
  information without destroying anything.
- **Use a per-principal `agent_id` so the HMC guard enforces per-user ownership.**
  verified: `operations_lpar.py:152` reads
  `current_owner = hmc.config.agent_id or "hmc-mcp"` and compares it to the parsed
  token owner, so two Bunson principals with different `agent_id`s would each see the
  other's partitions as foreign and refuse to mutate them — Bunson would lock itself
  out of its own estate.
- **Keep per-LPAR description reads and accept the cost.** verified:
  `get_lpar_description` (`ssh_commands.py:1013`) filters on a single
  `lpar_names=<one>`, and `run_hmc_command` (`ssh.py:34`) opens a fresh
  `asyncssh.connect` per invocation. A 200-partition lab on a few-minute reconcile
  interval is 200 HMC logins per sweep, which no HMC session limit tolerates.
- **Read the description over REST instead of SSH.** verified: unresolved and
  deliberately left so. `operations_composite.py:47` returns
  `"description": res.get("Description")` from the REST resource, while
  `ssh_commands.py:1022` states "The description is not exposed via the HMC REST
  API". Both cannot be true, and no mocked test can settle it. This ADR takes the
  conservative branch (SSH) so the design is correct either way; if live hardware
  shows REST works, the bulk read gets cheaper and this decision is amended, not
  reversed.
