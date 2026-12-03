# DAVETHAN JARVIS

Davethan's single-company command centre for conversations, knowledge, operational records, agents and governed workflow automation. The production runtime has an explicit fail-closed activation gate: it reports `production-pending` until the database, identity, audit, backup, recovery, archive and n8n checks are satisfied. Production action execution is limited to reviewed adapters and independent human approval; arbitrary shell, SQL, HTTP or model-directed execution is not provided.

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

Choose unique passwords of at least 14 characters when prompted. Browse to http://127.0.0.1:8000. Use fictional test records only. No open registration. To test approvals, submit as one user and review as another authorised user. In development, approvals are recorded but not executed. In production, only the reviewed action adapters can execute after the production-readiness gate passes and a second authorised person approves the exact payload.

## Tests

See the [requirements and test matrix](docs/REQUIREMENTS.md), [provider test guide](docs/PROVIDER_TESTING.md) and [production activation guide](docs/PRODUCTION_ACTIVATION.md) for verification coverage and remaining acceptance work.
For Linux deployment and recovery, see the [staging guide](docs/STAGING.md) and [deployment security assessment](docs/STAGING_SECURITY.md).

`pytest -q` uses temporary SQLite databases and does not call external services. `node --check static/app.js` validates JS syntax. Tests executed in the creation environment, not a fresh installation of the pinned requirements. Dependency versions need a separate security and compatibility audit.

## Persistence and conversations

See [Persistence](docs/PERSISTENCE.md) for PostgreSQL setup and [Vector retrieval](docs/VECTOR.md) for pgvector indexing and opt-in embedding configuration. CI provisions a disposable PostgreSQL 16 instance with pgvector. Its route test uses fixture embeddings and exercises sign-in, document indexing, retrieval, and conversation history.

Open **Conversations** in the dashboard to create, reopen, or delete a private thread. Each new turn uses the current prompt and up to three prior prompts for local document retrieval. The **Assistant** page retains its single-turn chat and browser voice controls.

Administrators can use **Agent Profiles** to run departmental summaries and explicitly select a tool. Record summaries are scoped to the selected department, knowledge lookup uses staff documents, and review requests enter the approval queue for a human decision.

## Optional hosted AI

Disabled by default. Set `JARVIS_AI_ENABLED=1`, `OPENAI_API_KEY`, and `OPENAI_MODEL` only after authorising the provider and setting billing limits. Optional `JARVIS_TOOL_CALLING_ENABLED=1` exposes only registered, bounded read tools for company records, authorised knowledge, GitHub activity and n8n workflow inventory; it can submit an n8n change request for separate human approval but cannot execute the change itself. All production writes still pass through the reviewed action adapters and production-readiness gate. Local mode performs keyword retrieval with document visibility filters, not semantic RAG. Do not send confidential data to an external provider unless the data owner has approved it.

## n8n example

`workflows/` contains the health check and two scheduled business report exports. See [n8n business workflows](docs/WORKFLOWS.md) for isolated configuration, execution history and current coverage. The exports are inactive on import.

## Deployment and safety

`deploy/` contains reference and staging configuration, not a one-command production installer. The default development configuration uses local sign-in and SQLite. The production activation gate requires HTTPS-only cookies, an exact host allowlist, PostgreSQL, enforced Google Workspace SSO, a verified signed audit chain, fresh backup and recovery evidence, immutable audit archival and a live n8n API check. See [Production activation](docs/PRODUCTION_ACTIVATION.md). This is a single-company platform, not a multi-tenant SaaS product. Record modules are not complete CRM/ERP applications. Patient data, financial transactions, arbitrary privileged commands and unrestricted autonomous execution are not supported.

See `docs/PHASES.md` for the full scope and outstanding work.

## Optional public-only discovery adapters

The admin dashboard includes on-demand public GitHub repository listing and fixed-domain HTTP checks. Enable with `JARVIS_PUBLIC_READ_ENABLED=1` only after authorising outbound requests. These are not private GitHub App access or server monitoring. Disabled by default; live calls have not been tested. A reachable HTTP response is not proof of application health.

## Historical release 0.2.0 extensions

Adds record updates via PATCH, TF-IDF ranked local document retrieval with access filters, 20 manually runnable local review definitions and persisted run history, departmental agent profiles (execution disabled), and a role-filtered briefing endpoint. Dashboard links expose briefings, review catalog and agent profiles. These are local reviews, not live n8n workflows. No neural embeddings, SSO, email sending, voice, PostgreSQL migration or live integrations are delivered in this increment. Existing pilot limitations remain. The ZIP includes no credentials or database.

## Historical release 0.3.0
Optional Google SSO, Hostinger IMAP header preview, semantic search endpoint, n8n workflow listing and browser voice controls. See `docs/RELEASE-0.3.md` for precise limitations. Export environment variables from a securely managed environment; `.env.example` is a reference, not automatically loaded. Google callback must use HTTPS; configure an approved Workspace domain and pre-provision test users. Do not enable external document embeddings until the data owner authorizes transmission. No SMTP delivery, workflow activation or production deployment is included.

New endpoints: GET /api/integrations, GET /api/mail/preview, GET /api/n8n/workflows, POST /api/knowledge/semantic (JSON prompt), GET /api/auth/google/start and callback. Semantic endpoint is API-only; browser knowledge page still uses local lexical retrieval. See `.env.example` for settings.
