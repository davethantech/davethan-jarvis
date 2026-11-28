# Persistent vector retrieval (development)

The administrator import endpoint accepts bounded text, PDF, DOCX and ODT batches. Enable `JARVIS_DOCUMENT_OCR_ENABLED=1` for scanned PDFs up to five pages and PNG files on Linux. Install Bubblewrap, Poppler and English Tesseract and set `JARVIS_REQUIRE_PARSER_SANDBOX=1` for filesystem/network namespaces. The parser receives a read-only executable, parser script and runtime libraries, with private temporary storage. Install the app under the staging release path outside protected home directories. Verify namespace access under the actual staging service identity before enabling binary ingestion. Invalid, oversized or unsupported files reject the whole batch.

Supply an `Idempotency-Key` header to resume an import or reindex batch. Import retries return the original document IDs. Reindex retries skip successfully recorded items. A crash between replacing vectors and recording progress may repeat the same embedding call. Use a new key when intentionally reindexing updated content.

Set JARVIS_DATABASE_URL to a disposable PostgreSQL instance with the vector extension already provisioned. Explicitly enable JARVIS_VECTOR_ENABLED and JARVIS_EMBEDDINGS_ENABLED and configure the embedding model and key in the process environment. These flags permit staff-visible document text and search prompts to be sent to the external embedding provider. Do not enable for confidential data.

POST /api/knowledge/index/{document_id} indexes an eligible staff document (administrator only). It embeds the entire body in overlapping passages of up to 1,200 characters, including the title with each passage. Reindex an existing document by calling this endpoint again. Existing single-vector entries remain searchable until successfully replaced. Failed embedding requests leave the previous index intact.

POST /api/knowledge/vector and vector-enabled RAG return the best matching passage per document with its document ID and zero-based character offsets into the body. Retrieval uses exact cosine similarity and excludes restricted, changed, or incompatible entries. Reindex changed documents manually. CI uses fixture embeddings and a disposable PostgreSQL instance. Live provider behavior has yet to be verified.

Run pytest with JARVIS_TEST_POSTGRES_URL pointing only to an expendable database with pgvector to exercise the PostgreSQL smoke test. Never use production credentials.
