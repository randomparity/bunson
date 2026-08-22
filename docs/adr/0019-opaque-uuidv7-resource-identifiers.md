# 0019 — Use opaque server-assigned UUIDv7 identifiers in every URL

## Status

Accepted (2026-08-22)

## Context

The agent-parity requirements asserted "stable IDs" without defining what an ID is.
The candidates in this domain are unusually tempting, because several natural keys
already exist and read well in a URL: `hmc_uuid`, `fqdn`, LPAR name, MAC address.

Each has a failure. An LPAR name is unique only within a CEC and is reused — Bunson
itself deletes an ephemeral LPAR and may create another with a generated name later. A
`fqdn` is a manual, mutable field. A MAC moves when a NIC is replaced. An `hmc_uuid`
is stable but exists only for LPARs, and is assigned by a system Bunson does not
control.

The deeper problem is what a natural key in a URL means: it makes identity a claim
about the world rather than about a row. `/systems/lpar-test-01` refers to whichever
partition currently holds that name, which is not the same resource across a
delete-and-recreate — and every audit record, log reference and client bookmark
pointing at it silently follows the rename.

This is baked into every client, audit record and log path on the first day of M0.

## Decision

Every resource ID is an opaque, server-assigned **UUIDv7**, and it is the only thing
that appears in a path segment. Natural keys are filterable attributes:
`/systems?fqdn=…`, not `/systems/host.example.com`.

Clients do not construct URLs. They follow the ones the API returns.

UUIDv7 rather than UUIDv4 because it is time-ordered, which keeps primary-key inserts
local in the index and makes IDs roughly sortable by creation — worth having for free
on tables that will hold millions of result rows.

## Consequences

An LPAR deleted and recreated with the same name is a *different* resource, with a
different ID and its own audit trail. That is the correct semantics for a system that
creates and destroys hardware, and it is exactly what a natural key would have
obscured.

IDs are unreadable to humans, so CLI ergonomics have to carry the weight — commands
accept names and resolve them, and human-facing output shows names alongside IDs.
That is a real cost in usability paid at the surface rather than in the data model.

Backend re-creation, renames and NIC replacement become invisible to clients, which is
the point.

Bunson's IDs are unrelated to `hmc_uuid`, so the reconciler maintains the mapping. It
already must, since Bunson tracks systems the HMC does not know about (x86) and
systems whose HMC identity is missing (unstamped LPARs — ADR 0002).

## Considered & rejected

- **Sequential integers.** judgment: leaks how many systems and jobs exist and how
  fast they are created, and makes enumeration trivial. It also makes two Bunson
  deployments impossible to merge or compare.
- **`fqdn` in the URL, Beaker-style.** judgment: familiar to operators coming from
  Beaker, and `fqdn` is explicitly a manual, human-owned field. A rename would break
  every stored reference, and dynamically provisioned systems have no meaningful fqdn
  before install completes.
- **`hmc_uuid` for LPARs.** judgment: only exists for one system kind, so URL shape
  would vary by kind and x86 would need something else. It is also assigned by the HMC,
  meaning Bunson's identity space would depend on a system it does not control.
- **UUIDv4.** judgment: correct and unordered, causing random index insertion on the
  largest tables. UUIDv7 gives the same opacity with better locality; there is no
  reason to prefer v4 here.
