# Production activation and action policy

JARVIS no longer reports itself as an isolated pilot. The runtime reports either
**production-pending** or **production**. Production actions remain disabled until
the production-readiness endpoint confirms every gate.

This is deliberately a bounded production execution model, not unrestricted
computer access. The AI may read the explicitly registered company/GitHub/n8n
sources and submit an approved n8n workflow request. Only the action adapters
registered in `approved_actions.py` may execute, and the existing independent
review, role revalidation, payload hash, single-execution claim and audit receipt
checks remain mandatory. Arbitrary shell, arbitrary SQL, arbitrary HTTP requests,
arbitrary n8n nodes, and unreviewed credential use are not enabled.

## Required controls

Set these in the JARVIS service environment or systemd credential store. Never
commit secrets or paste them into a chat.

| Setting / control | Required state |
|---|---|
| `JARVIS_DEPLOYMENT_MODE` | `production` |
| `JARVIS_PRODUCTION_ACTIONS_ENABLED` | `1`, only after every other gate passes |
| `JARVIS_SECURE_COOKIE` | `1`, behind HTTPS |
| `JARVIS_ALLOWED_HOSTS` | Exact comma-separated hostnames; no wildcard |
| `JARVIS_REQUIRE_POSTGRES` | `1`, with a live PostgreSQL DSN in `JARVIS_DATABASE_URL` |
| `JARVIS_AUDIT_HMAC_KEY` | Stable key, minimum 32 ASCII characters |
| `JARVIS_REQUIRE_GOOGLE_SSO` | `1`, with Google OIDC configured and verified |
| `JARVIS_BACKUP_STATUS_FILE` | Fresh successful backup marker (maximum age 30 hours) |
| `JARVIS_RECOVERY_STATUS_FILE` | Successful restore-rehearsal marker (maximum age 7 days) |
| `JARVIS_ARCHIVE_STATUS_FILE` | Fresh successful immutable audit-archive marker (maximum age 2 hours) |
| `JARVIS_ARCHIVE_BUCKET`, `JARVIS_ARCHIVE_BUCKET_OWNER`, `JARVIS_ARCHIVE_PREFIX`, `JARVIS_ARCHIVE_RETENTION_DAYS`, `JARVIS_ARCHIVE_STATE_DIR` | Independently controlled archive destination and retention |

The application also performs live database, signed-audit-chain and n8n API checks
before any approved action executes. A stale or missing backup, recovery or archive
marker closes the gate again. A failed check does not get bypassed by setting the
action-enable flag.

## Important: preserve the current SQLite data

The current single-VPS deployment has been running on SQLite. Setting a PostgreSQL
DSN without first migrating the data would make JARVIS start against a different
database and could make existing users, records, approvals and conversations appear
to be missing. Do not change `JARVIS_DATABASE_URL` or set
`JARVIS_REQUIRE_POSTGRES=1` until a verified SQLite-to-PostgreSQL migration has
been completed and the row counts and audit history have been reconciled.

Before the migration, take a database backup and stop the JARVIS service to prevent
writes during the copy. The first production audit key must be retained in the
approved secret store. For a legacy database that has no signatures yet, the new
`python -m audit_integrity bootstrap-existing` command signs the existing audit
rows once as an activation baseline. This proves integrity from that baseline
forward; it does not prove that historical records were unmodified before the
baseline was created. The command refuses to overwrite a partial or already-signed
chain.

## Readiness verification

After configuration, sign in as an administrator and open **Production readiness**.
The API is:

```text
GET /api/production/readiness
```

It runs the live checks and reports each failed gate without disclosing secret
values. The health endpoint reports:

- `mode: production-pending` while any gate is incomplete.
- `mode: production` and `production_actions: true` only after all gates pass.

All approved action execution and outbound workflow notification dispatch call the
same readiness guard. An incomplete gate returns HTTP 503 before an external action
is attempted.

## Scope of actions

The currently approved adapters are intentionally narrow: an allowlisted internal
record-status update, fixed-category notification relay, retry of a known failed
workflow delivery, and the governed n8n create/update/publish/unpublish/POST-webhook
lifecycle. n8n workflows are limited to the default-deny node allowlist in
`n8n_lifecycle.py`. Nodes that can send messages, access external systems, read
credentials, execute code or commands, query databases, or write files remain
blocked until a separate adapter and security review are implemented.

Production readiness is not a claim that every Davethan application or business
system has been integrated. Live email sending, CRM/ERP write adapters, private
GitHub write operations, and autonomous workstation administration remain outside
the current action registry.
