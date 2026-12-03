# Development database and intelligence changes

SQLite remains the default. For a **disposable development PostgreSQL database** with pgvector preinstalled, set JARVIS_DATABASE_URL in the process environment. Startup applies numbered migrations transactionally. The database administrator must provision the vector extension separately. No production database or automatic data migration is authorised. Existing SQLite data is not copied to PostgreSQL by this change.

The vector table is schema scaffolding only: embedding persistence and vector similarity queries are not implemented. The new RAG route retrieves authorised text locally; hosted generation requires explicit opt-in and excludes admin documents. Hosted citations are not validated. Agent runs perform deterministic read-only departmental summaries; they do not execute external tools or autonomous actions.

Test both database backends before staging. The SQLite tests are included; PostgreSQL runtime validation remains necessary.