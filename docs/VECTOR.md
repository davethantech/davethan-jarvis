# Persistent vector retrieval (development)

Set JARVIS_DATABASE_URL to a disposable PostgreSQL instance with the vector extension already provisioned. Explicitly enable JARVIS_VECTOR_ENABLED and JARVIS_EMBEDDINGS_ENABLED and configure the embedding model and key in the process environment. These flags permit staff-visible document text and search prompts to be sent to the external embedding provider. Do not enable for confidential data.

POST /api/knowledge/index/{document_id} indexes an eligible staff document (administrator only). It embeds the entire body in overlapping passages of up to 1,200 characters, including the title with each passage. Reindex an existing document by calling this endpoint again. Existing single-vector entries remain searchable until successfully replaced. Failed embedding requests leave the previous index intact.

POST /api/knowledge/vector and vector-enabled RAG return the best matching passage per document with its document ID and zero-based character offsets into the body. Retrieval uses exact cosine similarity and excludes restricted, changed, or incompatible entries. Reindex changed documents manually. CI uses fixture embeddings and a disposable PostgreSQL instance. Live provider behavior has yet to be verified.

Run pytest with JARVIS_TEST_POSTGRES_URL pointing only to an expendable database with pgvector to exercise the PostgreSQL smoke test. Never use production credentials.
