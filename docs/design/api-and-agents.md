# API, Auth, and Agent Parity

## Principle

**The REST API is the product.** CLI, MCP server, and (post-MVP) web UI are
thin clients. Any capability reachable by a human must be reachable by an
agent through the same endpoints with the same permission semantics — this is
a test requirement, not an aspiration.

## REST design

- OpenAPI-first: FastAPI generates the schema; schema is the contract used by
  client generation and MCP coverage checks.
- **Versioning**: path prefix `/api/v1`. Within a version, changes are
  additive only — new endpoints, new optional fields, new enum members are
  permitted; removing or renaming anything, tightening validation, or changing
  a field's meaning is not. Retiring a surface means a new version, with
  `Deprecation` and `Sunset` headers on the old one and a stated support
  window. Generated clients and MCP tool schemas pin a version, and the
  agent-parity matrix runs per version.
- **Identifiers**: every resource ID is an opaque, server-assigned UUIDv7.
  Natural keys — `hmc_uuid`, `fqdn`, MAC, LPAR name — are filterable attributes,
  never path segments. Clients do not construct URLs; they follow the ones the
  API returns.
- **Idempotency**: mutating POSTs that consume real resources — `/requests`,
  `/jobs`, reservations, power actions — accept an `Idempotency-Key` header.
  The server persists key → (request fingerprint, response) for a TTL, replays
  the stored response on a repeat, and returns 409 when the same key arrives
  with a different fingerprint. Without this an agent retrying `POST /requests`
  after a gateway timeout provisions hardware twice.
- JSON only; no legacy XML-RPC.
- Collections: uniform pagination (`?limit`/`?offset`), structured filtering
  (`?q=` Lucene-style as Beaker, or explicit field filters — pick explicit
  field filters for MVP, simpler and type-checked), stable ordering.
- Resource map (v1):

  | Resource | Operations |
  |---|---|
  | `/systems` | list/get/patch (manual fields, status), create (x86 static) |
  | `/systems/{id}/reservations` | create/release current |
  | `/systems/{id}/loans`, `/systems/{id}/policy`, `/systems/{id}/power` | manage |
  | `/systems/{id}/activity`, `/activity` | audit feed |
  | `/requests` | create (SystemSpec), get, cancel, list — dynamic provisioning entry point |
  | `/jobs` `/jobs/{id}/recipesets` `/recipes` `/recipes/{id}/results` | job model |
  | `/recipes/{id}/watchdog` | extend |
  | `/logs`, `/logs/{log_id}` | `POST /logs` opens a log and returns its opaque id; append and fetch by id thereafter. `log_id` is opaque and its storage location is resolved server-side |
  | `/zones`, `/networks`, `/networks/{id}/allocations` | zone and address inventory |
  | `/runners` | runner host registration, enable/drain/disable |
  | `/images`, `/pools`, `/sites`, `/backends`, `/users`, `/groups` | admin |
  | `/whoami`, `/auth/token` | identity introspection, token exchange |

- Errors: RFC 9457 problem details; provisioning failures carry structured
  step/status payloads.

## Authentication (D5)

- OIDC against the org IdP.
  - Humans: authorization code + PKCE (CLI uses device flow when no browser).
  - Agents/CI: client-credentials grant.
- Both land in the **same principal row**: JIT-provisioned User with groups
  from claims. `kind` (`human`/`agent`) is metadata for audit only.
- Long-lived automation: refresh-token or token-exchange endpoint
  (`/auth/token`) scoped to Bunson audiences; no Bunson-minted passwords.
- **Every bearer credential Bunson issues is stored as a hash verifier only** —
  enrollment tokens, agent system-bound credentials, handover tokens, and the
  break-glass secret alike. There is no endpoint at any privilege level that
  returns one; a lost token is re-issued, never recovered
  ([security.md](security.md)).
- Break-glass local admin for IdP-outage recovery: install generates a
  single-use secret printed once to the operator; the server stores only a
  hash verifier (never plaintext), which first-use validation checks. First
  use forces rotation to a second install-generated single-use secret — the
  recovery path stays entirely inside the secret mechanism; no Bunson-minted
  passwords persist. Scope during outage: admin role only, every action
  audit-tagged with its client class. The account disables when an operator
  with working IdP access revokes it, or automatically after 3 consecutive
  successful OIDC authentications post-outage; it must be re-seeded
  deliberately for the next outage.

## Authorization

- Server-side permission engine only; clients never compute access.
- Effective policy composes in two directions, and the asymmetry is deliberate:
  - **Union across systems and pools** — system policy ∪ policies of every pool
    containing the system, settled decision **D9** (overview.md), including its
    stated security consequence.
  - **Intersection with the zone** — the caller must additionally hold the
    permission on the system's `Zone`. Zone access is a gate, not a grant
    (ADR 0010): zone permission alone reaches nothing, and a pool grant without
    zone permission reaches nothing. This is the one place access is *narrowed*,
    and it is what makes a zone usable as a tenancy boundary against D9's
    deliberate widening.

  A principal holding a pool grant in a zone they cannot enter is denied. That
  case is specifically covered in the permission-engine tests and the
  agent-parity matrix, because it is the one a mixed composition rule gets wrong
  by failing open.
- Loans and quotas still constrain scheduling independently of grants.
- **Dynamic provisioning authorization**: CEC/backend candidates (system
  creation) are gated by a `provision` grant attached to SystemPools and
  Backends — creating an LPAR consumes that pool/backend's capacity, so it
  requires the same class of grant as reservation. A newly created
  LogicalSystem is stamped with an initial AccessPolicy: its creator holds
  `reserve`/`control`, admins hold `edit_policy`; no other principal has
  rights until policy is edited or the system joins a pool (D9 union then
  applies).
- Permissions: `view`, `reserve`, `provision` (create systems on a
  pool/backend), `control` (power/console), `edit_system`,
  `edit_policy`, `loan_self`, `loan_any`; admin role for backends/users/images.
  `view`, `reserve` and `provision` are the three that a Zone policy gates —
  an AccessPolicy attached to a Zone carries only those, since the rest are
  properties of a system rather than of entering a zone.
- Quotas (concurrent systems, reservation-hours) attach to principals/groups;
  enforcement at scheduling time.

## Agent parity requirements

1. **Coverage**: MCP tools map 1:1 onto REST resources; CI test asserts every
   REST operation is exposed as an MCP tool or listed in a documented
   exceptions file (expected exceptions: log upload, asset serving).
2. **Same evaluation**: one permission/quota code path; tests run the same
   operation matrix against a human principal and an agent principal and
   require identical outcomes.
3. **Audit**: every mutation records actor + client class from the canonical
   enumeration in data-model.md, so "what did the agent do" is answerable.
4. **Machine-readable everything**: no HTML-scraping surfaces, structured
   errors, opaque UUIDv7 IDs; blocking states (quota, no-candidate,
   queued-for-runner) return the blocker report from scheduling.md.
5. **Version negotiation**: agents declare a protocol version and the server
   declares a minimum supported one, with handover and reprovision as the
   upgrade points ([security.md](security.md)). This is distinct from the REST
   API version: a REST client can be redeployed, an agent baked into install
   media cannot.

## MCP server

- Stdin/stdout FastMCP process; config points at the API base URL + OIDC
  client credentials (or device flow interactively).
- Tools are thin REST wrappers with domain-flavored input schemas generated
  from OpenAPI; long-running operations (provisioning, installs) surface as
  submit + poll tools rather than blocking calls.
- Read tools include inventory search ("find me a CEC with 2 free SR-IOV
  ports on VLAN 42") backed by the same candidate-query code as the
  scheduler — one implementation, two frontends.

## CLI

- `bunson` Python CLI (httpx + generated client), commands mirror resources:
  `bunson request create`, `bunson system list`, `bunson reserve`, `bunson
  job submit`, `bunson watch`, `bunson results`.
- Output modes: human table and `--json` (agents and scripts use `--json`).

## Web UI (post-MVP)

Out of scope for MVP; constraint recorded now: the UI consumes the same REST
API and adds zero server-side endpoints except static hosting.
