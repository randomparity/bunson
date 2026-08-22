# 0007 — Delegate address management to a pluggable per-zone IPAM provider

## Status

Accepted (2026-08-22)

## Context

The design had no model for IP addresses, hostnames, or DNS, yet both install paths
require all three. The HMC's `InstallLPAR` job takes a client IP, gateway and netmask
as parameters and discovers nothing; the cloud-init seed bakes in a hostname and
network configuration. Nothing said where any of it comes from. `fqdn` existed on
`LogicalSystem` as a human-owned manual field, which cannot work for an LPAR that did
not exist a minute ago.

The organisation runs **NetBox** as its IPAM system of record. But NetBox does not
cover every zone, some segments are governed by existing lab DHCP, and the lab spans
zones whose networking differs. A single hard-wired strategy would be wrong somewhere
regardless of which one was chosen.

## Decision

Address management is delegated to an `IpamProvider`, one per zone, mirroring the
`BackendProvider` seam: `acquire` / `release` / `available`. Nothing outside the
provider branches on addressing mode.

Three implementations, and a zone declares which it uses:

- `netbox` — NetBox owns prefixes, VLAN topology, allocations and DNS names. Bunson
  allocates with `POST /api/ipam/prefixes/{id}/available-ips/` and releases through the
  same API.
- `pool` — Bunson holds `AddressPool` ranges and allocates from them, writing DNS
  through a configured hook.
- `external-dhcp` — lab DHCP and DNS own everything; Bunson records observed addresses
  and chooses nothing.

Bunson is explicitly **not** an IPAM system of record where NetBox covers a zone: it
holds a cache and asks for addresses. It never runs DNS in any mode.

## Consequences

Address availability becomes a scheduling predicate, and address acquisition becomes a
provisioning step with a compensating release — which is what ADR 0008 exists to
govern. `Network` and `Prefix` become the entities a nic constraint resolves against,
so a SystemSpec nic names a network rather than a bare VLAN id.

Three implementations for one seam is more surface than the "no abstraction until the
third repetition" rule normally allows. It is justified here because all three
implementations exist from day one and are driven by deployment reality rather than
anticipated need — the rule guards against inventing the second and third cases, not
against having them.

NetBox becomes a runtime dependency for zones that use it, which is a new external
system in the provisioning path. ADR 0008's cache-then-verify rule is what stops a
NetBox outage from becoming a total scheduling outage.

Bunson talks to NetBox over its REST API with an async HTTP client. The official
Python SDK is synchronous and cannot be called from the worker loops, so it is not
used.

## Considered & rejected

- **Bunson-held pools only.** judgment: would duplicate the organisation's system of
  record and guarantee divergence — two sources of truth for the same address space,
  reconciled by hand.
- **NetBox only.** judgment: makes a single external service a hard dependency for all
  provisioning everywhere, including zones it does not cover, and leaves no path for a
  segment governed by existing lab DHCP.
- **Delegate entirely to DHCP and discover the address afterwards.** verified: the HMC
  install job's parameter list (`jobs.install_lpar_job`, `jobs.py:648`) sends `nim_IP`,
  `nim_gateway`, `nim_subnetmask`, `lpar_IP` and `vlanid` — the client address must be
  known *before* submission, so NIM cannot work this way. It also blinds the scheduler
  to address exhaustion, turning a request-time blocker into an install-time failure.
  Retained as one mode among three, not as the strategy.
- **Use `pynetbox`, the official SDK.** verified: its client is synchronous
  (documented API is `nb.ipam.prefixes.get(...)`, no async variant), so every call from
  an asyncio worker would need a thread bridge. A handful of REST calls over the
  existing async HTTP client is smaller than the bridge.
