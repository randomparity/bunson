# 0001 — Consume hmc-mcp through its supported facade, and pin what is not

## Status

Accepted (2026-08-22)

## Context

Bunson imports hmc-mcp in-process (D4) — no service boundary. hmc-mcp's ADR 0029
declares `hmc_mcp.api` the only supported import path, with an exhaustive `__all__`
manifest frozen by a signature-digest test; anything reachable but unexported may
change without a compatibility release.

Bunson's design named several symbols outside that manifest, and three of them are
not merely unsupported but unusable: `hmc_dlpar_proc`, `hmc_dlpar_mem`
(`hmc_mcp.server_lpars`) and `hmc_install_lpar_os` (`hmc_mcp.server_vios`) are
synchronous MCP presentation-layer tools whose bodies call `asyncio.run()`. Bunson
is FastAPI with in-process asyncio workers, so every call site is already inside a
running loop, where `asyncio.run()` raises.

The audit found that **every** hmc-mcp symbol Bunson's provisioning path depends on
— the install composition, both job-polling helpers, `set_lpar_description`, and the
optical-media operations the ISO path needs — is outside `__all__`. This is not a
few rough edges; it is the whole critical path standing on surface that carries no
compatibility promise. hmc-mcp is also unpublished, untagged, and statically
versioned `0.1.0`, so a version pin carries no information.

## Decision

Import from `hmc_mcp.api` wherever a symbol exists there. Where one does not, record
the import in a pinned **unsupported-surface manifest** naming the symbol, the reason
no supported equivalent exists, and the upstream issue that will retire the entry.
The manifest shrinks as upstream lands the operations; it is a burn-down list, not a
permanent allowance.

Never import a symbol whose body calls `asyncio.run()`. A CI test walks Bunson's
source and fails on any such import, so the defect cannot return by a future
contributor's hand. The same test asserts every hmc-mcp import is either from
`hmc_mcp.api` or on the manifest.

Pin the dependency by **git tag**, not commit SHA: a tag can express hmc-mcp's
minor-release rule for facade changes, which is the entire compatibility contract,
and a SHA cannot.

## Consequences

Bunson carries a written list of its own technical debt against upstream, visible in
CI rather than discovered during an upgrade. Each upstream release requires
re-verifying the manifest, which is real recurring work and the point of the entry.

Until upstream extracts async operations, Bunson reimplements the DLPAR
resource-change document against `HMCClient.modify_logical_partition` — a small
amount of duplicated logic that must be deleted, not kept, when upstream lands its
own. `submit_job` and `wait_for_job` are client methods outside hmc-mcp's supported
lifecycle allowlist, so job polling is on the manifest too.

Requiring a tag obliges upstream to start tagging. That is one command against a
repository whose own ADR already documents tagging as the release procedure, so the
cost falls on a process that was already specified rather than on new machinery.

## Considered & rejected

- **Import the sync MCP tools and bridge with `anyio.to_thread.run_sync`.**
  verified: `rg -n 'asyncio\.run' src/hmc_mcp/_app.py` returns `184: return
  asyncio.run(fn())`, and `hmc_dlpar_proc` (`server_lpars.py:288`) wraps its async
  body in `_run`. A thread bridge does work, but each call spins a fresh event loop,
  a fresh TLS handshake and a fresh HMC logon — roughly 745 ms of session setup to
  avoid writing five lines of async. It also entrenches a dependency on presentation
  surface that upstream is free to delete.
- **Fork or vendor hmc-mcp.** judgment: the same person maintains both repositories,
  so the coordination cost a fork buys down does not exist, while the merge burden it
  creates is permanent.
- **Depend on a commit SHA.** verified: `git tag -l` in the hmc-mcp checkout returns
  nothing and `pyproject.toml:3` declares a static `version = "0.1.0"`, so today a
  SHA is the only thing that identifies a build. Rejected anyway because the property
  Bunson needs to observe is "the facade manifest changed", which is exactly what
  hmc-mcp's minor-release rule encodes and what a SHA cannot express.
- **Wait for upstream to export everything before starting.** judgment: the facade
  work is 6–8 issue-weeks against one maintainer who also owns a competing epic.
  Blocking Bunson on it trades a tracked, shrinking list for an idle quarter.
