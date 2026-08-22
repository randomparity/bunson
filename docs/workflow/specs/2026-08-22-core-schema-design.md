# Core schema and Alembic baseline design

## Status and authority

This specification implements [issue #6](https://github.com/randomparity/bunson/issues/6)
under scope token `q6-8c61c406`. Accepted ADRs 0005, 0014, 0015, and 0019 govern the
zone boundary, encrypted-secret shape, verifier separation, and identifiers. Cryptographic
operations belong to issue #9. Container, build, lock-audit, dependency, and workflow files
belong to issue #5.

## Goal

One Alembic revision creates the complete first persistence boundary for `Site`, `Zone`,
`Backend`, `User`, `Group`, `AuditLog`, `Secret`, `CredentialVerifier`, and
`IdempotencyRecord`. The same revision removes every object it creates when downgraded.
SQLAlchemy models expose the same schema to runtime code and Alembic.

## Schema shape

All entity primary keys are opaque UUIDv7 values assigned by Bunson's model defaults. Natural
keys remain ordinary unique/filterable attributes. A small Python 3.11-compatible UUIDv7
generator combines Unix epoch milliseconds, random payload bits, RFC 9562 version bits, and
the RFC variant without adding process-wide sequencing state.

`Site` carries unique `name`, `timezone`, and nullable `contact`. A `site_zone_memberships`
association represents the confirmed many-to-many Site↔Zone relationship without inventing a
primary site. `Zone` carries globally unique `name`, `kind`, `addressing_mode`, a nullable bounded
opaque UUID IPAM configuration reference, nullable DNS domain, and the boot-network ownership
flag. `Backend` belongs to a zone, has a kind and a unique name within that zone, and carries a
nullable bounded opaque UUID provider-configuration reference; no site foreign key exists.

`User` and `Group` are OIDC mirrors. Users have a unique `(issuer, subject)` identity,
display name, and the audit-only human/agent kind. Groups have a unique `(issuer, external_id)`
identity and display name. A membership table expresses the many-to-many claim mapping without
turning membership into a tenth domain entity.

`AuditLog` records an actor identifier, canonical client class, action, target kind and id,
JSONB diff summary, and creation time. Actor and target identifiers are deliberately not foreign
keys: audit rows must survive deletion and can refer to principals/resources introduced later.

`Secret` contains only kind, polymorphic scope kind/id, ciphertext, nonce, key version, creation
time, and nullable rotation time. It has no plaintext or verifier field. `CredentialVerifier`
is a separate table containing only verifier hash, algorithm, JSONB scope, expiration,
single-use flag, and consumption time; it has no ciphertext, nonce, or key version.

`IdempotencyRecord` stores the documented principal, endpoint, key, fingerprint, response status,
JSONB response body, and lifetime. A unique constraint on `(principal_id, endpoint, key)` makes
retries converge. Expiration and lookup indexes support later garbage collection and request
handling without introducing that behavior here.

## Constraints and failure behavior

Foreign keys reject orphaned site/zone/backend and membership relationships. Enumerated values
are check constraints so migration rollback does not leave PostgreSQL enum types behind. Required
binary and textual values are non-null; key versions and response statuses have conservative
non-negative/range checks. Single-use consumption policy and crypto validation remain application
behavior, not speculative triggers.

The upgrade creates tables in dependency order and the downgrade drops them in exact reverse
order. The migration does not create extensions or depend on PostgreSQL 18's `uuidv7()` function,
so it runs on the repository's PostgreSQL 17 test target.

## Security and trust boundaries

This change stores security-sensitive material but exposes no route or parser. Database writers
control model values. Database constraints restrict enum domains and relationship integrity;
later service layers remain responsible for authorization and input bounds. Ciphertext and nonce
are opaque bytes and cannot be mistaken for plaintext columns. Verifiers are structurally
non-decryptable because their table has no ciphertext seam. Audit JSON and idempotency response
JSON are persisted exactly as supplied by trusted service code; redaction and request validation
belong to those future call sites.

Crypto implementation (#9), key management, token hashing, API authorization, retention workers, and
OIDC synchronization are explicitly out of scope because this baseline only supplies their
persistence contracts.

## Tests and acceptance

Schema tests upgrade an empty PostgreSQL 17 database, inspect every table, column, foreign key,
unique/check constraint, and index that carries a documented invariant, and compare migration
metadata with runtime metadata. They prove representative ORM inserts receive UUIDv7 identifiers,
that natural keys do not become primary keys, and that Secret and CredentialVerifier cannot share
their prohibited fields. A downgrade to base leaves no Bunson tables. Offline migration rendering
continues to work with percent-encoded credentials, and `just verify` remains green.

## Considered approaches

- PostgreSQL 18 `uuidv7()` defaults were rejected because the repository tests PostgreSQL 17.
- A migration-defined UUID function was rejected because it would add a database-programming
  surface and extension/randomness decision not required by server-assigned API identity.
- PostgreSQL enum types were rejected because check constraints express the same closed values and
  reverse without separately managed type objects.
- Combining secrets and verifiers was rejected by ADR 0015: nullable mutually exclusive columns
  turn a structural guarantee back into convention.
