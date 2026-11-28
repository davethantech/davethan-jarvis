# Original delivery phases

This table records the initial pilot baseline. See the [current requirements and verification matrix](REQUIREMENTS.md) for the development branch.

| Phase | Delivered locally | Remaining before production |
|---|---|---|
| 1 | Prior GitHub static audit, confirmed hosting/identity/mail, architecture | VPS capacity, deployed mappings, CRM status, commercial licensing, archives, full dependency audit |
| 2 | FastAPI, SQLite pilot, dashboard, role checks, sessions, CSRF, login throttle, local onboarding, audit | PostgreSQL/Alembic migration, Google OIDC/MFA, multi-tenant controls, stronger distributed rate limits, hardened immutable audit |
| 3 | ACL-filtered keyword knowledge retrieval, optional prompt-only hosted inference adapter, approval requests | Semantic RAG, ingestion of PDF/Office, model cost accounting, tool execution, multi-turn context |
| 4 | Workflow inventory and a manual n8n health-check example | Install n8n, configure credentials, GitHub App, Hostinger IMAP/SMTP, monitoring, scheduled workflows |
| 5 | Local manual record creation/listing for sales, HR, projects, support, finance, subscriptions | Actual CRM/ERP/HR/service desk integrations, business rules, isolation, production API testing |
| 6 | Design direction only | Voice, evaluation, departmental agents and analytics |
| 7 | Local automated API tests, native deployment configuration examples | Browser tests, production security review, dependency audit, PostgreSQL tests, load/backup/restore tests, staging UAT, separate deployment approval |

This is a new isolated reference implementation based on the approved architectural direction, not a verified fork of AI-Ecosystem-Platform. Source reuse rights and repository baseline tests are unresolved. No external accounts or production systems are connected. No customer or employee data should be entered in the pilot.
