# DAVETHAN JARVIS — development release 0.3.1

A functional local reference implementation. NOT production-ready. No production credentials, external actions, or live integrations. Independent implementation aligned with the previously approved architecture; not a copy of the existing GitHub source.

## Run locally (Linux/macOS)

Requires Python 3.11+ and dependency installation access.

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py admin@example.invalid --role admin
python app.py employee@example.invalid --role employee
python app.py leader@example.invalid --role leadership
uvicorn app:app --host 127.0.0.1 --port 8000
```

Choose unique passwords of at least 14 characters when prompted. Browse to http://127.0.0.1:8000. Use fictional test records only. No open registration. To test approvals, submit as one user and review as another authorised user. Approval is recorded, never executed.

## Tests

See the [requirements and test matrix](docs/REQUIREMENTS.md) and the [isolated provider test guide](docs/PROVIDER_TESTING.md) for verification coverage and remaining acceptance work.
For isolated Linux installation and recovery, see the [staging guide](docs/STAGING.md) and [staging security assessment](docs/STAGING_SECURITY.md).

`pytest -q` uses temporary SQLite databases and does not call external services. `node --check static/app.js` validates JS syntax. Tests executed in the creation environment, not a fresh installation of the pinned requirements. Dependency versions need a separate security and compatibility audit.

## Persistence and conversations

See [Persistence](docs/PERSISTENCE.md) for PostgreSQL setup and [Vector retrieval](docs/VECTOR.md) for pgvector indexing and opt-in embedding configuration. CI provisions a disposable PostgreSQL 16 instance with pgvector. Its route test uses fixture embeddings and exercises sign-in, document indexing, retrieval, and conversation history.

Open **Conversations** in the dashboard to create, reopen, or delete a private thread. Each new turn uses the current prompt and up to three prior prompts for local document retrieval. The **Assistant** page retains its single-turn chat and browser voice controls.

Administrators can use **Agent Profiles** to run departmental summaries and explicitly select a tool. Record summaries are scoped to the selected department, knowledge lookup uses staff documents, and review requests enter the approval queue for a human decision.

## Optional hosted AI

Disabled by default. Set `JARVIS_AI_ENABLED=1`, `OPENAI_API_KEY`, and `OPENAI_MODEL` only in an isolated environment with an authorised API project and spending limits. User prompts are sent to the provider; company documents are not. No model tool access. Live API calls have not been tested. Local mode performs keyword retrieval with document visibility filters, not semantic RAG. Do not enter confidential data. The provider adapter is not a production quota system.

## n8n example

`workflows/` contains the health check and two scheduled business report exports. See [n8n business workflows](docs/WORKFLOWS.md) for isolated configuration, execution history and current coverage. The exports are inactive on import.

## Deployment and safety

`deploy/` holds reference configuration fragments, not an installation script. Do not apply to live systems. The pilot has local authentication instead of Google SSO and uses SQLite, not PostgreSQL. The cookie is not HTTPS-only by default to allow localhost testing. A remote deployment requires secure cookies, TLS, stronger rate limiting, identity integration, database migrations, operational controls and security testing. Local audit records are not tamper-proof. Admins can see all local records; this is a single-company pilot, not a multi-tenant customer platform. Record modules offer creation and listing, not complete business applications. No patient data, financial transactions, automated email sending, or privileged commands.

See `docs/PHASES.md` for the full scope and outstanding work.

## Optional public-only discovery adapters

The admin dashboard includes on-demand public GitHub repository listing and fixed-domain HTTP checks. Enable with `JARVIS_PUBLIC_READ_ENABLED=1` only after authorising outbound requests. These are not private GitHub App access or server monitoring. Disabled by default; live calls have not been tested. A reachable HTTP response is not proof of application health.

## Release 0.2.0 extensions

Adds record updates via PATCH, TF-IDF ranked local document retrieval with access filters, 20 manually runnable local review definitions and persisted run history, departmental agent profiles (execution disabled), and a role-filtered briefing endpoint. Dashboard links expose briefings, review catalog and agent profiles. These are local reviews, not live n8n workflows. No neural embeddings, SSO, email sending, voice, PostgreSQL migration or live integrations are delivered in this increment. Existing pilot limitations remain. The ZIP includes no credentials or database.

## Release 0.3.0
Optional Google SSO, Hostinger IMAP header preview, semantic search endpoint, n8n workflow listing and browser voice controls. See `docs/RELEASE-0.3.md` for precise limitations. Export environment variables from a securely managed environment; `.env.example` is a reference, not automatically loaded. Google callback must use HTTPS; configure an approved Workspace domain and pre-provision test users. Do not enable external document embeddings until the data owner authorizes transmission. No SMTP delivery, workflow activation or production deployment is included.

New endpoints: GET /api/integrations, GET /api/mail/preview, GET /api/n8n/workflows, POST /api/knowledge/semantic (JSON prompt), GET /api/auth/google/start and callback. Semantic endpoint is API-only; browser knowledge page still uses local lexical retrieval. See `.env.example` for settings.


## Production readiness

The release includes a fail-closed production readiness endpoint and an administrator dashboard page. See [Production enablement](docs/PRODUCTION_ENABLEMENT.md) for the exact requirements and the deliberately limited governed action scope. A deployed build is not automatically production-ready.
