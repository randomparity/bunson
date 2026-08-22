# 0005 — Make Zone the primary scope for hardware and network heterogeneity

## Status

Accepted (2026-08-22)

## Context

The design had one grouping entity, `Site`, and a non-goal ruling out "multi-lab
geographic distribution beyond a `Site` grouping". That was written assuming a single
homogeneous lab.

The actual deployment is not that. The lab is divided into zones, may cover multiple
sites, and hardware and network characteristics vary between them. Concretely: the
same VLAN ID means different things in different parts of the lab; the control plane
cannot assume it reaches every segment; zones correspond to teams; and address space
is per-segment, not global.

Every one of those facts lands on something the scheduler reads. A `Site` that is
purely organisational cannot carry them, and attaching them to `Backend` would be
wrong in a different way — a zone can contain several backends, and networks and
runner hosts belong to neither.

## Decision

`Zone` becomes the primary scope. A `Site` is an organisational grouping above it; a
zone may span sites where a stretched L2 domain does. Backends, networks, prefixes,
runner hosts and logical systems all key on zone; `LogicalSystem.site_id` becomes
`zone_id` with the site derived.

A zone is deliberately four boundaries at once — network, isolation, physical
grouping, and access/tenancy. It declares a `kind` (`dedicated` or `shared`) and an
`addressing_mode`.

Zone is a candidate predicate, and the cheapest and most selective one, so it runs
first. Cross-zone placement of a single RecipeSet is refused at candidate time. The
non-goal narrows accordingly: what remains out of scope is one job spanning zones and
a geo-distributed control plane — one Bunson instance, one Postgres.

## Consequences

VLAN IDs stop being global identifiers anywhere in the system. A SystemSpec nic names
a `Network` within a zone, not a bare VLAN number, which is a change to the request
format and therefore to every client that builds one.

Refusing cross-zone RecipeSets at candidate time is a real capability limit: a
two-host job cannot straddle zones even when both zones have capacity. It buys a
failure that is legible at request time instead of a partially-provisioned set that
cannot talk to itself.

Collapsing four boundaries into one entity is a simplification that will eventually
strain — someone will want a tenancy boundary that does not follow the network. When
that happens the right move is to split the concept deliberately, not to quietly
overload zone further.

## Considered & rejected

- **Keep `Site` and add the fields to it.** judgment: sites are how humans name
  buildings; zones are how the network is actually cut. Overloading site would mean
  either one site per network segment (making the organisational grouping useless) or
  network facts that do not hold across the site.
- **Attach network facts to `Backend`.** judgment: a zone typically holds several
  backends (an HMC plus a PXE segment), and networks, prefixes and runner hosts belong
  to no backend at all. The relationship runs the wrong way.
- **Model zone as a tag rather than an entity.** judgment: tags cannot carry an
  addressing mode, a provider config reference, or a foreign key from `Network`, and
  the scheduler needs all three.
- **Allow cross-zone RecipeSets.** judgment: the recipes in a set are meant to talk to
  each other, and zones are isolation boundaries — the common case is that they
  cannot. Supporting it would mean modelling inter-zone reachability, which is a much
  larger commitment than the feature is worth in MVP.
