# 0009 — Enforce the addressing-mode × install-method matrix at candidate time

## Status

Accepted (2026-08-22)

## Context

Install methods have hard addressing requirements that do not all hold in every zone.

NIM needs a static client IP known before the install job is submitted, because the
address is a job parameter — verified in `install_lpar_job` (`jobs.py:648`), which
sends `nim_IP`, `nim_gateway`, `nim_subnetmask`, `lpar_IP` and `vlanid` and discovers
nothing. PXE needs DHCP during the boot phase whatever the post-install addressing
looks like, and something must point booting machines at Bunson's TFTP root. ISO plus
cloud-init is the permissive case.

With zones declaring their own addressing mode, some (zone, image) combinations are
simply impossible. Left unmodelled, each becomes a request that schedules cleanly,
provisions hardware, and then hangs until the install deadline expires — with no
console to explain why, since there is none (ADR 0003). That is the worst failure mode
the system can produce: expensive, slow, and opaque.

## Decision

The compatibility matrix is declared in networking.md and enforced as part of the
install-feasibility candidate predicate. An incompatible (zone, image, addressing
mode) triple is **unschedulable**, and the request fails with a blocker report naming
the incompatibility — "image RHEL9-nim requires a static address; zone lab-b is
external-dhcp" — rather than a generic timeout.

The MVP matrix: NIM requires a static address, so it is infeasible in an
`external-dhcp` zone unless that zone can create DHCP reservations Bunson drives. PXE
requires DHCP for the boot phase, so a `pool`-mode zone needs either lab DHCP pointing
at Bunson's TFTP root or Bunson-managed proxyDHCP. ISO plus cloud-init works in all
three modes.

## Consequences

The most expensive and least diagnosable failure in the system becomes a cheap
request-time rejection. This is the single highest-value application of the blocker
report mechanism.

It also makes an existing deployment requirement enforceable rather than advisory: the
architecture already noted that netboot never starts without DHCP pointing somewhere,
but nothing checked it. Now a misconfigured zone is caught by the scheduler instead of
by a mystified operator.

The cost is that the matrix must be kept current as install methods and addressing
modes are added — a two-dimensional table that grows multiplicatively. It is small now
and worth watching; if a third dimension appears, the right response is capability
declarations on both sides rather than a bigger table.

A zone whose addressing mode is misdeclared makes valid requests unschedulable, which
is a new way to break a lab through configuration. The blocker report names the zone
and the mode, so the misconfiguration is legible from the failure.

## Considered & rejected

- **Discover the incompatibility at provision time via `can_satisfy`.** judgment:
  hardware would already be created, and for NIM the failure would not surface until
  the install deadline expired. `can_satisfy` exists to close races between the
  scheduler's decision and current backend state; a static incompatibility is not a
  race and does not belong there.
- **Let the request queue until an operator notices.** judgment: `max_wait` would
  eventually fail it with a generic report, which is the outcome the blocker-report
  design exists to avoid.
- **Require every zone to support every install method.** judgment: the addressing
  modes exist precisely because the zones differ; this would delete the requirement
  rather than satisfy it.
- **Encode the constraint on the Image instead of as a matrix.** judgment: the
  constraint is genuinely relational — it is a property of the method *and* the zone,
  not of either alone. Putting it on the image would force every image to enumerate
  compatible zones, which is the same table transposed and duplicated per image.
