# Persistent vector retrieval (development)

Set JARVIS_DATABASE_URL to a disposable PostgreSQL instance with the vector extension already provisioned. Explicitly enable JARVIS_VECTOR_ENABLED and JARVIS_EMBEDDINGS_ENABLED and configure the embedding model and key in the process environment. These flags permit staff-visible document text and search prompts to be sent to the external embedding provider. Do not enable for confidential data.

POST /api/knowledge/index/{document_id} indexes an eligible staff document (administrator only). POST /api/knowledge/vector searches stored vectors. The RAG endpoint uses this search when the vector flag is enabled. Restricted documents are excluded even for administrators. Re-index changed documents manually. The current implementation embeds only the first 6000 characters and uses exact similarity, not an approximate index. No live external service has been validated.

Run pytest with JARVIS_TEST_POSTGRES_URL pointing only to an expendable database with pgvector to exercise the PostgreSQL smoke test. Never use production credentials.