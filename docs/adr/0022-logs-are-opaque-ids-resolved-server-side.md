# 0022 — Address logs by opaque id, resolved server-side

## Status

Accepted (2026-08-22)

## Context

The result tree stored "log references", with the MVP realisation given as "local
filesystem path + served URL". Object storage was named as the eventual destination.

A stored URL is a decision that is very hard to reverse. Once result rows contain
`https://bunson.example/logs/2026/08/22/recipe-1234/console.log`, that string is in
the database, in every client that cached a result, and in every report exported from
one. Moving to object storage then means rewriting historical rows, keeping the old
URL shape alive as a redirect forever, or breaking references to results that already
exist. A test-result archive is exactly the kind of data people go back to years
later.

The MVP filesystem backend is otherwise fine, and there is no reason to build object
storage now. The only thing that needs deciding now is the *reference format*, because
that is the part that outlives the backend.

## Decision

Logs are addressed by an opaque `log_id`. `LogRef` holds `log_id`, owner, `backend`
(`fs` | `object`), an internal `locator`, size, content type and expiry. The client
surface is `/logs/{log_id}` and nothing else; the locator is never client-visible and
never stored in a result row.

Result rows reference `log_id`. Where the bytes live is resolved at serve time.

## Consequences

Adding an object-storage backend later is a new `backend` value and a resolver branch.
No schema migration, no client change, no rewritten history — and old logs can stay on
the filesystem while new ones go elsewhere, since the backend is per-`LogRef` rather
than global.

Serving goes through Bunson rather than direct to storage, which means an extra hop
and gives permission checks on log access for free. For an object-storage backend the
resolver can issue a redirect to a presigned URL and skip proxying the bytes, so the
hop is not inherent.

`expires_at` on the row is what lets the `gc` worker enforce retention
([operations.md](../design/operations.md)) — which is the only thing making an unbounded local
filesystem viable as the MVP backend at all.

Costs one indirection on every log fetch, and a `LogRef` row per log.

## Considered & rejected

- **Store the served URL in the result row** (the original design). judgment: cheapest
  now and the most expensive later, because the migration touches historical data that
  clients have already cached and exported. Test archives are long-lived by nature.
- **Store a filesystem path and construct the URL at render time.** judgment: better,
  and it still assumes the backend is a filesystem. The path shape leaks into the
  resolver and there is no place to record which backend a log lives on.
- **Build object storage now and skip the filesystem backend.** judgment: adds a
  deployment dependency for a single-lab MVP to solve a problem the opaque id already
  defers at no cost.
- **Use a content-addressed hash as the id.** judgment: attractive for deduplication,
  and it forces the whole log to exist before it has an id — which breaks streaming,
  and logs are streamed while a recipe runs.
