# Database persistence and production migration

SQLite remains the default for development and for the current VPS until the
explicit production migration is completed. Startup applies numbered migrations
transactionally.

Production activation requires a dedicated PostgreSQL database with pgvector
provisioned by a database administrator. The repository includes the guarded
`migrate_sqlite_to_postgres.py` utility for a quiesced SQLite source and a fresh,
empty PostgreSQL target. It verifies source integrity, foreign keys, per-table row
counts and hashes, identity sequences, and the signed audit chain. It deliberately
does not migrate browser sessions, login throttles or in-flight OIDC states, so
users must authenticate again. See [Production activation](PRODUCTION_ACTIVATION.md)
before performing that operation.

Migration 16 records whether each session was issued by local password or Google
Workspace. Once Workspace SSO is required, old password-authenticated sessions are
rejected and only Google-authenticated sessions are accepted.

The vector tables remain schema scaffolding: persistent embeddings and similarity
queries are not implemented. The RAG route retrieves authorised text locally;
hosted generation requires explicit opt-in and excludes admin documents. Hosted
citations are not validated. Agent runs perform deterministic read-only
departmental summaries; they do not execute arbitrary shell, SQL, HTTP, or
unreviewed external actions.

SQLite and disposable PostgreSQL migration behavior are exercised in CI. The live
VPS still requires the documented data migration, backup/restore rehearsal, SSO,
audit archive and provider acceptance before production actions are enabled.
