# Security

Normative home for trust boundaries and secret handling. Other documents describe
mechanisms; this one defines the boundaries those mechanisms are meant to hold, so
there is one place to check whether a change crosses one.

## Trust boundaries

| Boundary | What is on the far side | What must not cross |
|---|---|---|
| Control plane ↔ test code | User-supplied tmt plans from arbitrary git repos | Test code never executes on the host holding HMC, IPMI, NetBox, NIM or database credentials |
| Control plane ↔ reserved system | A tenant with root on hardware they were given | Any credential valid beyond that system and that reservation |
| Bunson ↔ shared HMC | Other hmc-mcp-based automation | Mutation of each other's partitions — enforced by ownership stamping, and only partially (architecture.md) |
| Bunson ↔ shared PXE segment | Another controller serving the same segment | Bunson answering for a machine it does not own |
| Bunson ↔ NIM master, NetBox, IdP | Systems with their own credentials and blast radius | Secrets in plaintext at rest, in logs, or in audit diffs |
| Tenant ↔ next tenant of a pooled system | The previous reservation's data and access | Credentials, seed data, or SSH access surviving handover |

## Secrets at rest

Bunson holds HMC credentials, IPMI credentials, NIM master credentials, NetBox API
tokens, OIDC client secrets and runner SSH keys. Between them they are the keys to the
lab, so their storage is a settled decision rather than an implementation detail.

Secrets are stored as **AES-GCM-encrypted columns** in Postgres behind a `SecretStore`
seam, with the key supplied to the process by the operator at start — never committed,
never in the database. There is no plaintext column at any point, and no endpoint at
any privilege level returns a secret's value. Key rotation is a documented re-encrypt
operation over the `Secret` table.

The seam exists so an external provider (Vault, a cloud KMS) can replace the
implementation without a schema change. It has exactly one implementation today and
should not grow a second until one is actually deployed.

## Bearer credentials are verifiers, not secrets

Agent enrollment tokens, agent system-bound credentials, reservation handover tokens
and the break-glass admin secret are **not** stored — only a hash verifier is
(ADR 0015). That verifier is `CredentialVerifier`, deliberately a different entity
from `Secret` so "cannot be decrypted" is structural rather than a convention someone
can break.
Issuance is the only time the value exists. A lost token is re-issued, never
recovered; there is no "show me the token" endpoint, and adding one would be a
security regression rather than a feature.

## Runner isolation

Runner-mode tmt executes user-supplied test plans fetched from arbitrary git
repositories, holding SSH keys to reserved systems. That is untrusted code by
construction, and it never runs on the control-plane host.

Test code executes only on **registered runner hosts** (`RunnerHost`): separate
machines, in or reachable from the zone they serve, with SSH reach to reserved systems
and no route to the HMC, IPMI networks, or Postgres. Container isolation on the runner
is defence in depth, not the boundary — the boundary is the host.

`on-system` mode, where the agent runs tmt locally on the reserved system, is a
per-pool opt-in with a stated consequence: test code then runs alongside the agent's
system-bound credential. It is acceptable because that credential is worthless on any
other system and the tenant already has root, but it is a choice a pool owner makes
rather than a default.

## Reuse of pooled systems

Release-to-pool rewrites the system's access policy and defers agent-credential
revocation to handover; the mechanism, its bounded idle window, and its fallback to
full reprovisioning are specified in [scheduling.md](scheduling.md).

The boundary it holds, and the one it does not: credential-clean reuse assumes the
previous tenant did not compromise the system's OS or agent. A tenant with root can
exfiltrate the agent's system-bound credential and use it to collect a later handover
on that same system. Credentials are worthless elsewhere, every exchange is
audit-logged, and exposure is bounded by the idle window — but this is not preventable
without hardware attestation, which is out of scope. Pools serving mutually
distrustful tenants set `reuse_policy: reprovision-always`.

## Artifact integrity

Boot and install artifacts — PXE kernels and initrds staged into the TFTP root, ISOs
uploaded to the VIOS media library — are verified against a **registered digest**
before staging or upload. A registry URL alone is not sufficient provenance for
something the lab will boot. Image registration therefore requires a digest, and
`upload_iso`'s host allowlist is a complement to this check, not a substitute:
the allowlist says where a file may come from, the digest says what it must be.

## Coexistence on shared segments

On a zone marked `shared`, another controller may serve the same PXE segment. The
rules are in [networking.md](networking.md): boot configuration only for MACs in
Bunson's inventory, never a wildcard default; no powering of IPMI targets absent from
inventory; and no Bunson-managed proxyDHCP in a shared zone. This is the PXE analogue
of ownership stamping, and it exists for the same reason — two controllers on one
segment, each assuming it is alone.

## Agent lifecycle

bunson-agent is baked into install media and then lives indefinitely on persistent
pooled systems, so a fleet of mixed vintages talks to an evolving server. The agent
carries a protocol version, declares it at enrollment and on heartbeat, and the server
declares a minimum supported version. Handover and reprovision are the upgrade points.
An agent below the minimum is refused and its system routed to reprovisioning rather
than left silently broken.

Bootstrap trust: the seed or customization asset pins the org CA (or Bunson's serving
certificate) so the agent's first contact is authenticated, and enrollment uses a
single-use, short-TTL token. Details in [provisioning.md](provisioning.md).

## Audit

Every mutation records the actor principal and the client class from the canonical
enumeration in [data-model.md](data-model.md) — including worker, agent-system and
break-glass calls. Secret values never appear in an audit diff; a change to a secret
records that it changed, not what it changed to.
