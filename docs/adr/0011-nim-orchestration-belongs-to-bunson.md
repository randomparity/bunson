# 0011 — Own per-install NIM orchestration in Bunson, not in hmc-mcp

## Status

Accepted (2026-08-22)

## Context

The design assumed the Image's `nim` variant carried a NIM master, SPOT and lpp_source
that the install path would use. Nothing consumes them: the HMC's `InstallLPAR` job
takes only `nim_IP`, `nim_gateway`, `nim_subnetmask`, `lpar_IP`, `vlanid` and a
timeout. It selects no SPOT, no lpp_source and no bosinst resource, defines no client,
and discovers nothing. IBM's design point is that the NIM client is already defined.

Bunson creates LPARs that did not exist a minute ago, so by definition they are never
already-defined NIM clients. Something must define the machine and allocate resources
per install, and the design named nobody. This is a hole in the critical deliverable.

The candidates are hmc-mcp, an operator prerequisite, or Bunson.

## Decision

Bunson owns it, as a `NimProvider` alongside `X86Provider`. Per install it connects to
the image's NIM master over SSH to run preflight (master reachable, SPOT and
lpp_source present), define the client machine, allocate the image's resources
including the `script` customization resource that installs bunson-agent, and
deallocate afterward — recorded as an undo hint so a failed install cleans up.

Preflight runs **before** hardware is created, so an unsatisfiable install is a
scheduling blocker rather than a two-hour timeout.

The overview non-goal narrows: Bunson does not manage NIM resource *inventory*
(registering SPOT/lpp_source, filesets, maintaining the master). It does perform
per-install client definition.

## Consequences

Bunson gains a second credentialed SSH relationship — to an AIX host that is not the
HMC — with its own secret, its own reachability requirement per zone, and its own
failure modes. That is real new surface and the main cost of this decision.

The Image `nim` variant's fields become meaningful, and `NimProvider` is where they
are consumed. The provider seam keeps NIM specifics out of the provisioner state
machine, which sees another step with an undo hint.

Preflight converts the worst-diagnosable failure class into a request-time blocker,
which matters disproportionately given there is no console (ADR 0003).

If hmc-mcp's upstream investigation finds that the HMC's `InstallLPAR` job accepts
more than the six parameters currently sent — a SPOT name, an lpp_source, a boot
adapter MAC — then some of `NimProvider`'s work moves back to the HMC and this
provider shrinks. That investigation is filed upstream; this decision is what makes
M3 possible without waiting for its answer.

## Considered & rejected

- **Put NIM orchestration in hmc-mcp.** verified: `HMCConfig`'s credential fields
  (`host`, `user`, `password`, `ssh_key_file`, `config.py:126-170`) describe exactly one
  host — the HMC. Supporting a NIM master means a second credential set, a second SSH
  target in `ssh.run_hmc_command`, and a second host for every HMC-CLI quoting guard to
  reason about. hmc-mcp's ADR 0013 also partitions the package by HMC resource domain,
  and `nim`, `spot` and `lpp_source` are not HMC resources — there is no honest module
  for them. It would be a second product inside the first.
- **Require operators to pre-define every NIM client.** judgment: dynamically created
  LPARs get a new name and address each time, so this would mean manual work per
  provision — which defeats dynamic provisioning, the product's reason to exist. In
  practice it would confine NIM to long-lived pooled LPARs.
- **Drop NIM from MVP and ship ISO + cloud-init only.** judgment: would revisit D2 and
  abandon the AIX and NIM-shop workflows that motivate PowerVM support. The ISO path
  does not cover what NIM users need.
- **Have Bunson drive NIM through the HMC rather than over SSH.** verified: no such
  path exists — the HMC job carries no NIM resource parameters at all
  (`jobs.install_lpar_job`, `jobs.py:663-674` builds exactly six job parameters), and
  the HMC has no NIM administration API to proxy.
