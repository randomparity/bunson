# 0015 — Store bearer credentials as hash verifiers only

## Status

Accepted (2026-08-22)

## Context

Bunson issues several bearer credentials: agent enrollment tokens, agent system-bound
credentials, per-reservation handover tokens, and the break-glass admin secret. Only
the last had a stated storage rule — "the server stores only a hash verifier (never
plaintext)". The others were unspecified, and unspecified defaults to "a column",
which defaults to something readable.

These differ from the credentials in ADR 0014 in a way that matters. HMC and IPMI
credentials are secrets Bunson *presents* to other systems, so Bunson must be able to
recover their values. Bearer credentials are secrets other parties present *to*
Bunson, so Bunson only ever needs to check them. Encrypting them would be strictly
worse than hashing: the same operational burden, and a decryptable value where none is
needed.

The distinction is easy to lose in implementation if both live in one table with a
`ciphertext` column that a verifier could be squeezed into.

## Decision

Every bearer credential Bunson issues is stored as a **hash verifier only**, in
`CredentialVerifier` — deliberately a separate entity from `Secret`, with
`verifier_hash`, `algo`, `scope`, `expires_at`, `single_use` and `consumed_at`, and no
ciphertext column. "Cannot be decrypted" is then structural rather than a convention
someone can quietly break by adding a field.

Issuance is the only moment the value exists. A lost token is re-issued, never
recovered. There is no endpoint at any privilege level that returns one, and adding
such an endpoint would be a regression rather than a feature.

The rule that was stated for break-glass now covers all four uniformly.

## Consequences

A leaked database yields no usable bearer credential, only verifiers. Combined with
ADR 0014, the two tables have genuinely different risk profiles and the schema says so.

Support flows must be built around re-issuance rather than recovery — "resend the
enrollment token" cannot exist; "issue a new one and invalidate the old" is the shape.
That is a small ergonomic cost paid every time and worth it.

`single_use` and `consumed_at` on the row make single-use enforcement a database
property rather than application bookkeeping, which is what makes handover-token
replay a non-issue.

## Considered & rejected

- **Store bearer credentials encrypted in `Secret` alongside everything else.**
  judgment: one table is simpler, and it grants a capability nothing needs —
  recovering a bearer token's plaintext. It also invites a well-meaning "resend token"
  endpoint later, because the value would be there to send.
- **Store them in plaintext because they are short-lived.** judgment: the enrollment
  token's TTL covers a full install deadline (hours by default), and an agent
  system-bound credential lives for the whole reservation. "Short" is long enough.
- **One table with a nullable `ciphertext` and a nullable `verifier_hash`.** judgment:
  makes the invariant a convention enforced by review rather than by shape. A single
  future migration adding a value column to the wrong rows would silently undo it.
- **Reuse the existing `AccessPolicy` machinery for token scope.** judgment: access
  policies grant permissions to principals over systems; a credential's scope is which
  system and reservation the bearer is bound to. Conflating them would let a token's
  scope be widened by a policy edit, which is not a relationship anyone wants.
