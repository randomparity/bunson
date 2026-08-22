# Overview

## Goals

1. **Track lab inventory**: physical systems (IBM "CECs"), logical partitions
   (LPARs), and x86 machines with CPU, memory, disk, and PCIe adapters
   (SR-IOV physical functions and ports, dedicated slots).
2. **Reserve systems**: manual reservation, loans, access policies, groups —
   the Beaker workflow, minus legacy baggage.
3. **Provision dynamically**: a user request like "ppc64le, 8 dedicated cores,
   64 GiB RAM, 2 SR-IOV ports on VLAN 42, RHEL 9" is matched against capacity
   and an LPAR is created, configured, installed, and handed over. Provisioning
   after creation/reservation is the critical deliverable.
4. **Run tests and report results**: Beaker's Job → RecipeSet → Recipe model
   with the tmt harness (fmf metadata in git) and container-based execution.
5. **Backend modularity**: PowerVM via HMC is the first backend; x86
   (IPMI + PXE) ships in the MVP; further backends plug into the same
   `BackendProvider` interface.

## Non-goals (MVP)

- Web UI (post-MVP; the API is designed so the UI is a thin client).
- SAN/fabric zoning automation (hmc-mcp gap; NPIV requests map pre-zoned
  fabric resources in MVP, see provisioning.md).
- NIM master *inventory* management: registering SPOT/lpp_source resources,
  managing filesets, and maintaining the NIM master are out of scope — it is
  an existing, pre-configured service. Bunson does perform the **per-install**
  NIM work (define the client machine, allocate the image's resources,
  deallocate afterward) over SSH via its `NimProvider`, because the HMC's
  install job carries only network parameters and a freshly created LPAR is by
  definition not yet a defined NIM client.
- Console access: no vterm/SOL capture in MVP. `console_url` returns `None`
  for PowerVM; a pre-enrollment install failure is diagnosed from HMC job
  status and reference codes alone — see provisioning.md, Diagnosis floor, and
  [ADR 0003](../adr/0003-no-console-capture-in-mvp.md).
- Cross-zone placement of a single RecipeSet, and a geo-distributed control
  plane. Zones *are* first-class in MVP and may span sites (see
  [networking.md](networking.md)); what stays out of scope is one job spanning
  zones, and running more than one Bunson instance against more than one
  Postgres.
- Being an IPAM system of record. Where NetBox covers a zone, NetBox owns
  prefixes, allocations and DNS names; Bunson holds a cache and asks for
  addresses. Bunson never runs DNS.
- Firmware update orchestration (hmc-mcp can do it; not exposed in MVP).
- Beaker compatibility (XML-RPC, beah, task RPMs, `bkr` CLI).

One related rule is an invariant rather than a scope note, so it does not relax
after MVP: **untrusted test code never executes on the control-plane host**.
Runner-mode tmt runs only on registered runner hosts
([security.md](security.md)).

## Terminology

| Term | Meaning |
|---|---|
| CEC | Central Electronics Complex — a physical PowerVM managed system |
| LPAR | Logical partition on a CEC |
| HMC | Hardware Management Console — management appliance for CECs |
| VIOS | Virtual I/O Server — service partition providing vSCSI/vNIC/SEA |
| SR-IOV PF / port | Physical function / physical port of an SR-IOV adapter; logical ports (LPORTs) are carved from ports and assigned to LPARs |
| DLPAR | Dynamic LPAR — live CPU/MEM/adapter adjustment |
| NIM | Network Installation Management — AIX/Linux network installer on Power |
| tmt / fmf | Test Management Tool / Flexible Metadata Format (tmt.readthedocs.io) |
| Recipe | One system's share of a job: hardware spec + install spec + tmt plan |
| Provider | Backend adapter implementing `BackendProvider` for one hardware family |
| Zone | Unit of network and hardware heterogeneity: an L2 scope, an isolation boundary, a physical grouping, and a tenancy boundary at once. Sits under `Site` and may span sites |
| Addressing mode | Per-zone choice of who owns IP allocation: `pool`, `external-dhcp`, or `netbox` |
| IPAM | IP address management. Bunson delegates it per zone via an `IpamProvider` |
| NetBox | The org's IPAM system of record; authoritative for prefixes, allocations and DNS names where it covers a zone |
| Prefix | A CIDR block on a `Network`, the unit addresses are allocated from |
| Runner host | Registered machine that executes runner-mode tmt containers; never the control-plane host |

## Settled decisions

D1–D9 are frozen pre-ADR decisions, retained by number because more than twenty places in
these documents reference them. **Every decision from here forward is an ADR** under
[`docs/adr/`](../adr/); this table is its index, and the `Record` column links the
records that elaborate or amend a row. An ADR can retire a decision with a
supersession banner, which a table row cannot — that is why the scheme changed.

| # | Decision | Consequence | Record |
|---|---|---|---|
| D1 | Include Beaker's Job/RecipeSet/Recipe + results model | Harness = tmt + fmf in git; no task RPM repo, no beah | — |
| D2 | ppc64le install supports both NIM-driven and ISO + cloud-init | Image registry carries per-image install variants | — |
| D3 | LPAR lifecycle is a per-request policy: `ephemeral` (delete on release) or `persistent` (return to pooled inventory) | Inventory must model pooled LPARs; scheduler may re-match persistent LPARs | — |
| D4 | Stack: Python ≥3.11, FastAPI, Postgres, SQLAlchemy 2 + Alembic, in-process asyncio workers | hmc-mcp imported directly as a library — no service boundary | [0001](../adr/0001-consume-hmc-mcp-through-the-supported-facade.md), [0004](../adr/0004-one-hmc-session-per-backend-flow.md) |
| D5 | Auth: OIDC; agents are the same principals as humans | Single permission engine; audit records actor + client class | — |
| D6 | ppc64le inventory truth is auto-synced from the HMC; HMC wins on technical facts | Reconciler loop; manual entry only for physical/organizational metadata and x86 | [0002](../adr/0002-lpar-ownership-by-stamp-or-job-correlation.md) |
| D7 | x86 in MVP via IPMI (ipmitool) + PXE netboot | Second BackendProvider; TFTP/HTTP boot assets managed by Bunson | — |
| D8 | MVP surfaces: REST API + CLI + MCP server; GUI post-MVP | API-first; MCP/CLI are thin clients; agent-parity is a test requirement | — |
| D9 | Effective access policy = system policy ∪ policies of all pools containing the system (authorized by user during design review, 2026-08-21) | Deliberate widening vs Beaker's single-active-policy model: adding a principal to any pool grants access to every system in every pool sharing that principal; loans and quotas still constrain scheduling independently | [0010](../adr/0010-zone-access-is-a-gate-not-a-grant.md) narrows this: zone access intersects |
