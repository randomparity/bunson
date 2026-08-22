# 0014 — Store secrets as encrypted columns behind a SecretStore seam

## Status

Accepted (2026-08-22)

## Context

Secrets appeared throughout the design with no storage discipline stated anywhere. The
data model had "IPMI address/credentials ref", implying a store that was never
defined; HMC credentials appeared only as a deployment-docs item; the break-glass
secret was the sole credential with a stated rule ("the server stores only a hash
verifier").

With zones, NetBox and NIM added, Bunson holds HMC credentials, IPMI credentials, NIM
master credentials, NetBox API tokens, OIDC client secrets, and runner SSH keys.
Between them that is the keys to the lab, in one Postgres database, and how they are
stored is the kind of decision that becomes very expensive once production data
exists.

## Decision

Secrets are stored as **AES-GCM-encrypted columns** in Postgres behind a `SecretStore`
seam. The key is supplied to the process by the operator at start — never committed,
never in the database. `Secret` rows carry `ciphertext`, `nonce` and `key_version`;
there is no plaintext column at any point, and no endpoint at any privilege level
returns a secret's value. Key rotation is a documented re-encrypt operation over the
table, which `key_version` exists to make resumable.

The seam is narrow and has exactly **one** implementation. It exists so an external
provider (Vault, a cloud KMS) can replace the implementation later without a schema
change, and it should not grow a second implementation until one is actually being
deployed.

## Consequences

The encryption key becomes an operational dependency: it must be supplied at start,
backed up separately from the database, and rotated deliberately. A database backup
alone is no longer sufficient to restore the system, which is a property worth stating
in the deployment docs because it is a surprise otherwise.

Storage is now uniform, so "where do IPMI credentials live" has one answer, and the
deployment docs describe one mechanism instead of several.

`key_version` on every row means a rotation can proceed incrementally and be
interrupted without corrupting the table.

The seam is a small speculative allowance against the project's own no-premature-
abstraction rule, taken because the user asked for the replacement path explicitly and
because retrofitting an interface after every call site reads columns directly is
materially harder than defining it once.

## Considered & rejected

- **Plaintext columns with the threat model documented.** judgment: cheapest, and the
  hardest of the options to change once production data exists — every backup, replica,
  and `pg_dump` becomes a credential leak, and the migration later has to re-key every
  row while the system runs.
- **Require Vault or a cloud KMS from day one.** judgment: stronger posture and a hard
  new deployment dependency — a service to run, monitor and recover for a single-lab
  MVP. Reachable later through the seam at the cost of one implementation.
- **Use Postgres `pgcrypto` and keep the key in the database.** judgment: encrypts at
  rest against a stolen disk and not against a compromised database, which is the more
  likely of the two. A key stored beside the ciphertext is an obfuscation.
- **Delegate to the OS keyring or systemd credentials.** judgment: does not survive the
  multi-backend case — Bunson holds N sets of HMC and IPMI credentials keyed by
  backend, which wants rows and foreign keys, not a flat keyring namespace.
- **Reuse hmc-mcp's config mechanism for HMC credentials specifically.** verified:
  `HMCConfig` reads credentials from environment variables or a TOML profile
  (`config.py:118-170`) and has no secret-store abstraction — `password` is a plain
  `str` field, so it appears in `repr()` and `model_dump()`. It is built for a
  single-host CLI, not a server holding credentials for many HMCs. Bunson constructs
  configs explicitly from `Secret` rows instead (ADR 0004).
