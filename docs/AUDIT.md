# Audit integrity

Set `JARVIS_AUDIT_HMAC_KEY` to a high-entropy ASCII secret of at least 32 characters in the isolated application environment. Every new audit entry is signed with HMAC-SHA256 over its identity, event, detail, timestamp and previous signature. Existing entries remain visible as unsigned history. After signing begins, writes require the same key. Keep the secret outside the database and public repository.

Administrators verify the chain via `GET /api/audit/integrity`. Save its verified head ID and signature in an independent store if you need to detect complete rollback or replacement of the database. The application does not currently automate those checkpoints or support signing-key rotation.

Users with audit permission can filter `GET /api/audit` by exact `event`, `actor` or an exclusive `before` ID. Record updates log which fields changed without copying their values. Agent task and workflow entries record profile IDs, worker principals, outcomes and linked run IDs. Global multi-tenant isolation, centralized secret rotation, immutable external retention and compliance review remain open.
