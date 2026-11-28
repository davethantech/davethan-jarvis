# Audit integrity

Set `JARVIS_AUDIT_HMAC_KEY` to a high-entropy ASCII secret of at least 32 characters in the isolated application environment. Every new audit entry is signed with HMAC-SHA256 over its identity, event, detail, timestamp and previous signature. Existing entries remain visible as unsigned history. After signing begins, writes require the same key. Keep the secret outside the database and public repository.

Administrators verify the chain via `GET /api/audit/integrity`. With the same database and signing credentials as the service, run `python -m audit_checkpoint export NEW_PATH` to capture a verified head. Transfer the file to independent storage and protect it from replacement. Later, run `python -m audit_checkpoint verify CHECKPOINT_PATH` to check the current chain against that earlier head. The exporter refuses to overwrite an existing file. Storage-enforced immutable retention, scheduled exports and signing-key rotation remain outstanding.

Users with audit permission can filter `GET /api/audit` by exact `event`, `actor` or an exclusive `before` ID. Record updates log which fields changed without copying their values. Agent task and workflow entries record profile IDs, worker principals, outcomes and linked run IDs. Global multi-tenant isolation, centralized secret rotation, immutable external retention and compliance review remain open.
