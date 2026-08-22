# 0017 — Serve boot configuration only for MACs Bunson owns

## Status

Accepted (2026-08-22)

## Context

The non-goals rule out Beaker *compatibility*, but say nothing about operational
coexistence. In practice Bunson will be introduced into a lab that already has
something — Beaker, Foreman, a hand-rolled PXE setup — controlling some of the same
segments and some of the same IPMI targets, and both will run side by side through the
transition.

This is the PXE analogue of the shared-HMC problem the design already solves with
ownership stamping, and it has the same shape: two controllers, each written as though
it is alone. The failure modes are worse than on the HMC, because DHCP and TFTP have
no ownership concept at all. A wildcard `default` entry in a pxelinux configuration
answers for *every* machine that PXE-boots on the segment, including machines Bunson
has never heard of. Two DHCP responders on one segment is a race decided by timing.

## Decision

Three rules, all enforced by Bunson rather than assumed of the environment:

- Bunson writes boot configuration **only for MACs present in its own inventory**,
  keyed per MAC. It never writes a wildcard or `default` entry.
- Bunson refuses to power an IPMI target that is absent from its inventory.
- A zone marked `shared` **forbids Bunson-managed proxyDHCP** outright. In a shared
  zone the existing DHCP infrastructure must be the one pointing machines at Bunson's
  TFTP root.

`Zone.kind` (`dedicated` | `shared`) is what carries the operator's declaration of
which situation a segment is in.

## Consequences

A machine unknown to Bunson that boots on a Bunson-served segment gets no answer from
Bunson and falls through to whatever else is there — which is the correct behaviour
during a transition and makes incremental migration possible, one machine at a time.

A `shared` zone needs its existing DHCP to be configured to point at Bunson, which is
a manual step Bunson cannot perform. Combined with the addressing matrix (ADR 0009),
a shared zone with no such configuration is unschedulable for PXE and says so at
request time rather than hanging.

Refusing to power unknown IPMI targets means an operator who registers a machine
partially — IPMI address but no MAC, say — gets a refusal rather than a surprise power
cycle of production hardware. Worth the occasional confusion.

None of this is airtight. Another controller can still answer for a machine Bunson
owns, and Bunson cannot detect that from its own side. These rules bound the damage
*Bunson* can do to others; they do not protect Bunson from a misconfigured neighbour.
Saying so plainly is better than implying symmetry.

## Considered & rejected

- **Assume dedicated segments and document the requirement.** judgment: the transition
  period is exactly when the assumption is false, and a violated documented assumption
  here means wrongly netbooting someone else's machine — destructive and hard to
  attribute.
- **Use a wildcard default entry that chain-loads local disk.** judgment: still answers
  for machines Bunson does not own, and races the legitimate controller for them. A
  polite wrong answer is still a wrong answer.
- **Detect other DHCP responders and refuse to start.** judgment: attractive, and
  unreliable — a quiet responder is invisible until the moment it matters, so the check
  would fail open exactly when it counted. The operator declaration via `Zone.kind` is
  honest about being a declaration.
- **Let Bunson run proxyDHCP in shared zones with a lower response priority.**
  judgment: DHCP has no priority; it has whoever answers first. "Usually loses the
  race" is not a property to build on.
