# JARVIS business integration programme

## Approved decisions

- Business system of record: Davethan CRM (`davethancrm`).
- Communication: Google Workspace.
- Scope: company-wide.
- JARVIS implementation repository: `davethan-jarvis`, based on `develop`.
- Production VPS remains untouched during implementation and acceptance.

## Repository findings

1. JARVIS already has FastAPI authentication, role checks, audit logging, approval records, bounded OpenAI tool calling, an n8n lifecycle adapter and Google OIDC sign-in.
2. Google OIDC currently requests identity-only scopes (`openid email profile`). It is not Gmail or Calendar access.
3. Davethan CRM's current `script/routes/api.php` exposes only `purchased-module`. The operational Leads, Clients, Projects, Tasks and Invoices routes are under the authenticated browser `account` route group. JARVIS must not scrape those routes or impersonate a browser session.
4. Existing JARVIS read tools query its own local `records` and `documents` tables. Those are not the CRM system of record.

## Target architecture

JARVIS remains the orchestration and policy layer. Davethan CRM remains authoritative for business records. Google remains authoritative for mail and calendar.

```text
JARVIS FastAPI
  ├── Identity/session + RBAC + CSRF
  ├── Tool registry and model orchestration
  ├── Integration policy + audit + approval binding
  ├── CRM adapter ── HTTPS service API ── Davethan CRM / Laravel
  ├── Google adapter ── OAuth delegated user access ── Gmail + Calendar
  ├── n8n adapter ── existing governed lifecycle
  └── Knowledge adapter ── ACL-filtered CRM metadata + approved documents
```

No shared database credentials, browser-cookie reuse, unrestricted SQL, or cross-tenant lookup is permitted.

## Implementation work packages

### WP0 — shared integration policy (this branch)

- Add `business_integrations.py` with strict CRM origin validation, resource allowlists, field allowlists, role capabilities, minimal Google scope mapping and stable approval fingerprints.
- Add unit tests for default-deny permissions, unsafe CRM origins, unknown resources/scopes and deterministic fingerprints.
- These primitives do not claim that either external service is connected.

### WP1 — Davethan CRM service API (CRM repository)

Add a dedicated versioned API namespace, e.g. `/api/jarvis/v1`, protected by a dedicated service credential (prefer short-lived OAuth2 client credentials or signed service tokens), not a human browser session. Enforce tenant/company scoping and the existing Worksuite permission model on every request.

Initial read endpoints:
- `GET /api/jarvis/v1/leads`
- `GET /api/jarvis/v1/clients`
- `GET /api/jarvis/v1/projects`
- `GET /api/jarvis/v1/tasks`
- `GET /api/jarvis/v1/invoices`

All endpoints: pagination, bounded page size, updated-since filter, stable IDs, minimal response fields, explicit tenant scope, no private notes/files/passwords, and consistent 401/403/422 responses. Include `/health` with no business data. Add audit events for service-principal access.

Write endpoints must be a later gated slice. Start with request/preview operations only; approved mutations must bind approval to canonical payload hash, tenant, resource, record ID, actor and expiry. Never expose arbitrary model mass assignment.

### WP2 — JARVIS CRM adapter

- Add an async HTTPX adapter using `JARVIS_CRM_URL` and a server-side service token.
- Read only the five allowlisted resource types. Enforce per-role and per-tenant policy before every call.
- Add pagination and timeouts; disable redirects; redact tokens and personal data from logs.
- Add model tools for lead pipeline summaries, client lookup, project/task status and invoice status (not payment initiation).
- Keep writes disabled until WP1's API, independent approval and idempotency contracts are accepted.

### WP3 — Google Workspace

- Keep Google OIDC login separate from Google API authorisation.
- Request incremental, least-privilege scopes: Gmail read-only, Gmail compose (draft only), Calendar read-only, Calendar events (only if event creation is enabled).
- Store refresh tokens encrypted server-side, linked to the JARVIS user and Google subject; never expose tokens to browser JS or model context.
- Implement Gmail search/thread metadata read and draft creation first. Sending email is a separate high-risk capability and remains disabled until explicit approval and a send-specific acceptance suite exists.
- Implement Calendar read and event-draft/create behind separate permissions and approval policy.
- Validate state, nonce, PKCE, issuer, audience, hosted domain and verified email; support revocation and disconnect.

### WP4 — company-wide orchestration

- Expand registered tools to CRM, Gmail, Calendar, GitHub, n8n and approved company knowledge.
- Tool outputs are untrusted data. Enforce ACLs at retrieval time; do not rely on the model to filter.
- Add provenance to every response: source system, record IDs, fetched-at time and permission scope.
- Add cross-system workflows only as preview/draft first (e.g. CRM lead follow-up -> Gmail draft; project overdue summary -> calendar draft). Execution requires independent review where policy says so.

### WP5 — staging and release

- Provision dedicated CRM service identity, Google OAuth app, test users and staging credentials. Never commit secrets.
- Migrate/verify PostgreSQL and existing readiness prerequisites separately.
- Run automated CI and staging acceptance against synthetic/test tenant data.
- Do not enable production actions or restart the VPS until all readiness checks, restore rehearsal, security review and explicit deployment approval pass.

## Environment contract

Add secrets only to the secret manager / service environment:
- `JARVIS_CRM_ENABLED=0`
- `JARVIS_CRM_URL=https://<crm-origin>`
- `JARVIS_CRM_SERVICE_TOKEN=<secret>`
- `JARVIS_GOOGLE_GMAIL_ENABLED=0`
- `JARVIS_GOOGLE_CALENDAR_ENABLED=0`
- Google OAuth client ID/secret and encrypted token-store key.

Feature flags remain off by default. Never place secrets in `.env.example` with real values.

## Acceptance tests

### JARVIS policy and adapter
- Reject HTTP, URL credentials, path/query/fragment in CRM origin.
- Reject unknown resources and fields; default-deny unknown roles and capabilities.
- Enforce tenant ID on every CRM query; a user cannot read another tenant's records by changing query parameters.
- 401/403/429/5xx from CRM produce safe errors; no token or response body secrets in logs.
- Pagination cannot exceed configured maximum; duplicate pages and cursor loops terminate safely.
- Record-level ACL filtering is applied before tool results enter the model context.
- Stable payload fingerprint changes when tenant, record, operation or payload changes.

### CRM API
- Service token missing/expired/revoked -> 401; insufficient scope/tenant -> 403.
- Each read endpoint returns only its documented fields, with bounded pagination.
- Tests prove no cross-company records, private notes, file contents, HR data or credentials are returned.
- Audit event includes principal, tenant, route, resource, result and correlation ID, but not token or sensitive body.
- Write endpoints remain unavailable until their approval contract is enabled.

### Google
- OAuth state/nonce/PKCE mismatch, unverified email, wrong hosted domain and revoked refresh token fail closed.
- User A cannot access User B's Gmail or Calendar connection.
- Gmail read returns only authorised message metadata/body according to granted scope.
- Gmail compose creates a draft; it does not send.
- Calendar read is read-only; event creation requires the separate capability and approval.
- Disconnect/revoke removes stored refresh token and subsequent calls fail closed.
- Google API errors are redacted and retried only for safe transient failures.

### End-to-end business acceptance
1. Ask JARVIS for leads needing follow-up; response matches CRM staging records and cites CRM record IDs.
2. Ask for overdue projects and tasks; response respects company/employee permissions.
3. Ask for an invoice status; JARVIS returns status only and cannot initiate payment.
4. Ask for a reply to a lead; JARVIS prepares a Gmail draft linked to the CRM lead; no email is sent.
5. Ask to schedule a project review; JARVIS prepares a calendar event draft; no event is created without the configured approval.
6. Ask for another tenant's customer; access is denied and audited.
7. Disable either connector; tools fail closed and report disconnected rather than falling back to stale local records.
8. Verify every answer identifies its source and fetch time; every denied or approved action has an audit event.

## Exit criteria

- CRM and Google staging connections are live-verified, not merely marked configured.
- All unit, integration, ACL, OAuth, browser and end-to-end acceptance tests pass.
- No unapproved external writes, email sends, deployments or financial operations are possible.
- Production readiness review is independently signed off before any deployment.
