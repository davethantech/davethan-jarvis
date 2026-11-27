# Release 0.3 — implementation and verification boundary

Independent derivative of the 0.2 pilot, not of the public AI-Ecosystem-Platform. No production access or deployment. 19 local automated tests passed; browser speech was not manually tested. Mocked embedding and n8n results do not establish connectivity. OIDC tests cover start and rejected state, not a successful real Google login. The existing SQLite schema and local sessions remain. No live credentials included.

## New adapters
- Google OIDC authorization code with PKCE, short-lived single-use state, nonce and domain checks, signed JWT validation, approved existing accounts, subject binding. Review account linking and identity lifecycle before production. Local password sign-in remains available; enforce Workspace MFA and disable local login in production before rollout.
- Hostinger IMAP: read-only INBOX, last 20 headers, deterministic subject categories, no attachments or messages marked read intentionally. No SMTP execution.
- OpenAI embeddings: opt-in external transmission of staff-visible text and query; excludes admin-only documents even for admins. Up to 50 recent documents, truncated text, on-demand vectors, no persistent vector index or grounded generation. Staff classification does not imply clearance to transmit; require data owner approval before enabling.
- n8n: first page of local API workflow inventory, no import or activation.
- Voice: browser SpeechRecognition and SpeechSynthesis, support varies; browser may transmit audio to its vendor. No automatic execution.

## Remaining release gates
Live Hostinger inventory and credentials, verified source ownership, production PostgreSQL/Alembic/pgvector, secure SSO lifecycle and MFA enforcement, SMTP approval-bound delivery, full n8n installation and 20 functional workflows, private GitHub App, product/CRM/ERP adapters, metrics collection, document ingestion and grounded generation, agent execution and advanced analytics, browser/end-to-end/load/security/dependency/restore tests, separate deployment approval. No claim of production completion.
