# 0016 — Verify boot and install artifacts against a registered digest

## Status

Accepted (2026-08-22)

## Context

Two paths pull binaries from the network and hand them to hardware to execute.

`X86Provider` downloads the Image's PXE kernel, initrd and rootfs from registry URLs
and stages them into the managed TFTP root, from which lab machines netboot them. The
design specified no verification of any kind.

`upload_iso` pushes an ISO into the VIOS media library, and hmc-mcp enforces a
configured **host allowlist** on the source URL. That is real protection, and it
answers a different question from the one that matters here: the allowlist constrains
*where* a file comes from, not *what* the file is. An allowlisted host that is
compromised, or that has had an image replaced in place, passes the check.

An unverified kernel staged into the TFTP root is executed by every machine that
netboots it, at the highest privilege there is, before any of Bunson's other controls
exist.

## Decision

Boot and install artifacts are verified against a **registered digest** before staging
or upload. Image registration requires a digest for the `iso` and `pxe` variants; a
registry URL alone is not sufficient provenance for something the lab will boot.

The digest complements the allowlist rather than replacing it: the allowlist says
where a file may come from, the digest says what it must be. Both apply to the ISO
path; the digest is the only control on the PXE path today.

A digest mismatch fails the provisioning step with the expected and actual values
recorded, and never stages the artifact.

## Consequences

Image registration becomes slightly more work — a digest must be computed and supplied
— and that friction is the mechanism, since it forces someone to state what the image
is at the moment it enters the registry.

Updating an image in place at its source URL now breaks provisioning until the
registry entry is updated. That is the intended behaviour: a silently changed boot
kernel is precisely the event being guarded against.

Signature verification is deliberately not required, only digests. Signatures would be
stronger, but they need a key distribution story the project does not have, and a
digest already closes the "the artifact changed" case that motivates this. The Image
schema carries an optional signature field so the stronger check can be added without
a migration.

## Considered & rejected

- **Rely on the ISO host allowlist alone.** verified: hmc-mcp's allowlist
  (`config.py:161-176`, enforced at `operations_storage.py:264-300`) matches on host and
  optional port only, and fails closed on an empty list — good, and orthogonal. It
  cannot detect a changed file on an allowed host, and it does not apply to the PXE
  path at all.
- **Rely on HTTPS for transport integrity.** judgment: protects the transfer, not the
  artifact. It says nothing about whether the file at the other end is the one that was
  reviewed.
- **Require signatures rather than digests.** judgment: stronger and needs a signing
  key, a distribution mechanism, and a revocation story. Deferred behind an optional
  field rather than blocking the check that is available now.
- **Verify after staging rather than before.** judgment: leaves a window in which a
  machine can netboot an unverified kernel, which is the entire failure being
  prevented.
