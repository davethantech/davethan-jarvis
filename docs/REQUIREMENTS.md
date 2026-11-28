# Requirements traceability

The rows below distinguish implementation, automated evidence and acceptance dependencies. The application is an isolated single-company pilot.

| Requirement | Implementation | Automated evidence | Outstanding acceptance work |
|---|---|---|---|
| PostgreSQL persistence and migrations | `persistence.py`, branch migrations 1–7 | PostgreSQL CI exercises schema migrations, inserts, reports and application routes | Backup, restore, migration rehearsal and load testing |
| pgvector and cited RAG | `vector_store.py`, `intelligence.py`, `docs/VECTOR.md` | Fixture embeddings with real pgvector, passage retrieval beyond the legacy cutoff and staff ACL | Live model/embedding validation, bulk reindexing and file ingestion |
| Conversation continuity | `conversations.py`, Conversations dashboard | API ownership, contextual turns, history and removal. Chromium flow with a dictated follow-up | Browser-provider and retention-policy acceptance |
| WF01–WF20 business automations | [Per-workflow inventory](WORKFLOWS.md), `workflows/`, `business_reports.py`, `operational_workflows.py` | n8n imports and runs the two report exports and all eighteen authenticated event exports against disposable Jarvis. API tests cover permissions, deduplication, alert thresholds and approval creation | Provider-side collectors, scheduled polling for externally supplied observations, external notifications, independent staging acceptance and end-to-end action execution for approved proposals |
| Departmental agents and tool discovery | [Agent inventory](AGENTS.md), `intelligence.py`, `agent_tools.py` | Tests exercise manual scope, staff-only knowledge, employee rejection and catalog behavior | Product validation for permissions tailored beyond the pilot role set |
| Model-directed multi-step orchestration | `agent_orchestration.py`, Agent Profiles dashboard | Mock structured model selections, four-step boundary, duplicate detection, department rejection, safe context, provider timeout and human-review stop | Live provider and interrupted-run recovery. Persisted results, job queues and enforced account budgets remain open |
| Human approval | `app.py`, `agent_tools.py`, `operational_workflows.py`, Approvals dashboard | Separate reviewer, payload hash, replay guards, local execution remains disabled, service-generated approval tests | Policy-approved execution adapters and independent staging reviewer tests |
| RBAC, sessions and credentials | `app.py`, `access_admin.py`, `.env.example` | CSRF, concurrent throttle, role change audits, session revocation, restricted API and browser controls | Tenant isolation, managed secret rotation, deployment-enforced HTTPS and distributed security verification |
| SSO and identity | `integrations.py` | Mock token callback, state replay, identity binding conflicts | Live test Workspace, OAuth client and HTTPS callback |
| Audit integrity and reporting | `audit_integrity.py`, `app.py`, `enterprise.py`, [Audit documentation](AUDIT.md) | Signed append chains, tamper detection, filtered search, redaction and PostgreSQL verification | External checkpoints, immutable retention, signing-key rotation and more complete change coverage |
| Executive and operations dashboards | `static/app.js`, `app.py`, `enterprise.py` | API and browser checks for key user flows and role controls | Staging user acceptance, richer operational views and performance checks |
| Frontend controls for agents, knowledge, workflows, users and audit | `static/app.js` and matching APIs | Chromium sign-in, conversation continuity, cited answer, agent form and role visibility. Targeted API tests cover remaining controls | Broader browser compatibility and complete frontend scenario coverage |
| Voice commands and confirmation | `static/app.js`, [Voice instructions](PROVIDER_TESTING.md) | Chromium stubs speech APIs and verifies that dictation does not submit and the read-aloud text matches the reply | Microphone permissions, audio quality, actual speech-service processing and live agent speech acceptance |
| External integrations | [Integration and credential inventory](PROVIDER_TESTING.md), `integrations.py`, `github_activity.py` | HTTP and provider mocks as listed. n8n real in CI with synthetic payloads | Dedicated non-production test endpoints, provider accounts, normalized collectors and destination credentials |
| Security, deployment and release | `docs/AUDIT.md`, `deploy/`, `.github/workflows/ci.yml` | Standard app and security regression tests, disposable database, n8n and Chromium checks | Dependency review, independent security assessment, secret management, tenant separation, staging acceptance and separate deployment authorization |

On 28 November 2026, `pip-audit -r requirements.txt` identified advisories for the previous Starlette, PyJWT and pytest versions. After upgrading the pins and their FastAPI dependency, a second scan returned no known vulnerabilities for the resolved Python requirements. This check covers known package advisories at the time of the scan. Container, host and deployment security assessment remains open.

## Staging engineering

| Requirement | Implementation and evidence | Remaining |
|---|---|---|
| Tenant boundary | One application process and database per tenant, trusted host allowlist, secure host-only sessions, and a two-database PostgreSQL regression for rejected cross-tenant sessions, documents and audit reads | Separate least-privilege roles on the staging host and any shared-process tenancy |
| Managed credentials | `credentials.py` supports systemd service credentials and tests precedence and invalid-file handling | Host-level provisioning, overlapping rotations, and audit signing-key rotation |
| Bulk knowledge | `knowledge_import.py` supports atomic bounded UTF-8 TXT, Markdown and CSV ingestion, private visibility by default and bounded reindexing | Binary formats, resumable jobs and representative file-load testing |
| Staging release and recovery | [Native staging guide](STAGING.md), systemd/Nginx templates, versioned installer, guarded rollback, and a disposable PostgreSQL backup/restore drill | VM and HTTPS acceptance, retained encrypted backups, RPO/RTO, load and infrastructure monitoring |
