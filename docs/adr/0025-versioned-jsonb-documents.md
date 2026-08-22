# 0025 — Version embedded JSONB documents and read them through an up-converter

## Status

Accepted (2026-08-22)

## Context

`SystemSpec` is stored as JSONB, validated by pydantic, with a GIN index over
flattened constraint paths so candidate queries stay in SQL. It is embedded in
`Request` rows and, more importantly, in `Recipe` rows — which are part of the durable
job record and are meant to be readable and re-runnable long after they were
submitted.

The spec is not a stable shape. This change set alone adds `zone` and replaces bare
`vlan` numbers with network selectors, and more will follow as backends are added.
Nothing said what happens to a Recipe written under the old shape.

The two obvious answers are both bad. Migrating old rows in place rewrites history —
a Recipe would no longer say what was actually submitted, and a re-run would not
reproduce the original request. Not migrating means the validator must accept every
shape it has ever accepted, forever, with no record of which is which.

## Decision

Every embedded JSONB document carries `schema_version`. Readers pass documents through
an **up-converter** to the current in-memory shape; **old rows are never rewritten in
place**.

Evolution rule: additive changes within a version (new optional fields, new enum
members); anything else bumps the version and ships a converter from the previous one.
Converters chain, so a version-1 document reaching version-4 code passes through three
small, individually testable functions.

## Consequences

Durable Recipes stay replayable across releases, and a Recipe keeps saying what was
actually submitted — which is what makes a job record worth keeping.

The cost is a converter per version bump, kept forever. They are small and pure, and
they are the kind of code that must be tested against real stored documents rather
than synthetic ones; a fixture corpus of documents at each historical version is part
of the deal.

Validation happens after conversion, so the pydantic model only ever describes the
current shape. That keeps the model clean, which is most of the benefit — the
alternative smears every historical variation into one permissive schema.

The GIN index is over the flattened current shape, so a version bump that changes
indexed paths needs an index rebuild, and queries must not assume old rows are indexed
under new paths. This is the one place where "never rewrite old rows" has a real cost,
and it is worth noting before someone discovers it as a mysteriously slow query.

## Considered & rejected

- **Migrate JSONB documents in place on schema change.** judgment: rewrites the
  historical record. A Recipe is evidence of what was asked for; a migrated Recipe is
  evidence of what a later migration thought was asked for, and a re-run no longer
  reproduces the original.
- **Accept any shape and validate leniently.** judgment: the permissive schema grows
  monotonically, every field becomes optional, and the validator stops catching real
  errors. There is also no way to tell which shape a given row is in.
- **Normalise SystemSpec into relational tables instead of JSONB.** judgment: gives
  schema evolution through ordinary migrations, and the spec is a nested,
  sparse, backend-varying document — the case JSONB exists for. It would also undo the
  design's deliberate choice to keep candidate queries in SQL over a GIN index.
- **Version the whole row rather than the document** (a `recipe_v2` table). judgment:
  duplicates every query and join per version, for a document that changes far more
  often than the row around it.
