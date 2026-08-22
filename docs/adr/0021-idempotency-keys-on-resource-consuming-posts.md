# 0021 — Honour Idempotency-Key on resource-consuming mutations

## Status

Accepted (2026-08-22)

## Context

`POST /requests` is the dynamic-provisioning entry point. It creates real hardware —
an LPAR on a real CEC, consuming real capacity, taking a real address.

Agents are first-class callers by design (D5, D8): CI pipelines, MCP tools, scripts.
Every one of them retries on a network error, and none of them can distinguish "the
request never arrived" from "the request succeeded and the response was lost". A
gateway timeout after a successful `POST /requests` is indistinguishable, from the
client's side, from a failure.

The consequence is not a duplicate row. It is a second LPAR, provisioned, occupying
capacity, with nobody expecting it — and the fix is manual, because Bunson has no way
to know the two requests were meant to be one.

Long-running submit-then-poll operations make this more likely rather than less: the
MCP tools are explicitly designed as submit-and-poll, so the submit call is exactly the
one whose response an agent may lose.

## Decision

Mutating POSTs that consume real resources — `/requests`, `/jobs`, reservations, power
actions — accept an `Idempotency-Key` header.

The server persists `key → (request fingerprint, response)` in `IdempotencyRecord`,
unique on (principal, endpoint, key), with a TTL. A repeat with the same key and the
same fingerprint replays the stored response. A repeat with the same key and a
*different* fingerprint returns 409 — that is a client bug, and reporting it is more
useful than either creating a second resource or silently returning the first one's
result.

Scoping the key per principal means one caller's key cannot collide with or read
another's.

## Consequences

An agent can retry safely, which is what makes the API honest about being
agent-first. Without it, "agents are the same principals as humans" is true for
permissions and false for reliability.

`IdempotencyRecord` needs its own retention: the TTL bounds the table, and the TTL
length is a real trade — too short and a slow retry creates a duplicate, too long and
the table grows. It is configuration, defaulting to hours rather than minutes because
provisioning is slow.

Storing the response body means responses are held twice for the TTL. For these
endpoints the bodies are small.

The header is optional, so a client that omits it gets today's behaviour. That is a
deliberate compromise for ergonomics — `curl` by hand should stay easy — and it means
the protection is opt-in for callers who need it. The generated client and MCP tools
send one by default, so the paths that matter are covered.

## Considered & rejected

- **Make the operations naturally idempotent with a client-supplied resource name.**
  judgment: works well when the client has a meaningful name to supply and forces one
  into existence when it does not. It also changes the resource model to satisfy a
  transport concern, and conflicts with opaque server-assigned IDs (ADR 0019).
- **Deduplicate by hashing the request body alone, without a key.** judgment: two
  genuinely distinct requests for identical hardware are legitimate and common — "give
  me two of these" is a normal ask. Body-hash deduplication would silently merge them.
- **Do nothing and let operators clean up duplicates.** judgment: the cleanup is manual
  and the duplicate is expensive. This is the failure the API is most likely to produce
  in normal operation and the cheapest to prevent.
- **Require the header rather than making it optional.** judgment: stronger guarantee,
  and it breaks every hand-rolled `curl` and makes the API hostile to explore. The
  generated clients supply one, which covers the automated callers who are the ones
  that retry.
