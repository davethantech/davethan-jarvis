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
| `JARVIS_REQUIRE_GOOGLE_SSO` | `1`, with Google OIDC configured and a successful Workspace sign-in verified |
| `JARVIS_GOOGLE_SSO_STATUS_FILE` | Recent successful SSO callback marker (maximum age 7 days) |
| `JARVIS_BACKUP_STATUS_FILE` | Fresh successful backup marker (maximum age 30 hours) |
| `JARVIS_BACKUP_S3_URI`, `JARVIS_BACKUP_S3_OWNER` | Off-host S3 backup prefix and expected 12-digit AWS account owner; uploads are verified as SSE-S3 encrypted |
| `JARVIS_RECOVERY_STATUS_FILE` | Successful restore-rehearsal marker (maximum age 7 days) |
| `JARVIS_ARCHIVE_STATUS_FILE` | Fresh successful immutable audit-archive marker (maximum age 2 hours) |
| `JARVIS_ARCHIVE_BUCKET`, `JARVIS_ARCHIVE_BUCKET_OWNER`, `JARVIS_ARCHIVE_PREFIX`, `JARVIS_ARCHIVE_RETENTION_DAYS`, `JARVIS_ARCHIVE_STATE_DIR` | Independently controlled archive destination and retention |

The application also performs live database, signed-audit-chain and n8n API checks
before any approved action executes. A stale or missing backup, recovery or archive
marker closes the gate again. Google SSO must complete at least one successful
Workspace callback within the last seven days. Enforce MFA for the JARVIS Workspace
users in Google Workspace admin policy; this application verifies the OIDC identity
and domain but cannot read or enforce the Workspace MFA policy itself. Once SSO is required, the application
rejects both new password sign-ins and previously issued password-authenticated
sessions; only sessions issued by the Google callback are accepted. A failed check
does not get bypassed by setting the action-enable flag.

## Backup and archive workers on the existing VPS

The release includes a daily PostgreSQL backup timer and a 15-minute signed audit
archive timer. Both run as the existing `jarvis` service account; neither needs a
second VPS. Install the systemd units after PostgreSQL, AWS CLI and the service
configuration are ready:

```bash
install -o root -g root -m 0644 deploy/jarvis-backup.service /etc/systemd/system/jarvis-backup.service
install -o root -g root -m 0644 deploy/jarvis-backup.timer /etc/systemd/system/jarvis-backup.timer
install -o root -g root -m 0644 deploy/jarvis-restore.service /etc/systemd/system/jarvis-restore.service
install -o root -g root -m 0644 deploy/jarvis-audit-archive.service /etc/systemd/system/jarvis-audit-archive.service
install -o root -g root -m 0644 deploy/jarvis-audit-archive.timer /etc/systemd/system/jarvis-audit-archive.timer
systemctl daemon-reload
systemctl enable --now jarvis-backup.timer jarvis-audit-archive.timer
```

Create `/etc/jarvis/pg_service.conf` as root-owned and readable by the `jarvis`
group, with a `[jarvis_production]` service pointing only to the production
database. Create a separate `[jarvis_restore]` service pointing only to an empty
`jarvis_restore_*` database. Set `PGSERVICEFILE=/etc/jarvis/pg_service.conf`
and `PGPASSFILE=/etc/jarvis/pgpass`; the password file must be owned by `jarvis`
and mode `0600`. The restore target must have the same compatible PostgreSQL
major version and the pgvector extension installed by the database administrator.
Do not point the restore service at the production database.

Configure `JARVIS_BACKUP_SERVICE=jarvis_production`,
`JARVIS_RESTORE_SERVICE=jarvis_restore`,
`JARVIS_BACKUP_STATUS_FILE=/var/lib/jarvis/backup-status.json`,
`JARVIS_RECOVERY_STATUS_FILE=/var/lib/jarvis/recovery-status.json`,
`JARVIS_BACKUP_DIR=/var/lib/jarvis-backups`,
`JARVIS_BACKUP_S3_URI=s3://YOUR-BUCKET/YOUR-PREFIX` and the bucket-owning
12-digit `JARVIS_BACKUP_S3_OWNER` in the root-only service environment. Give the
VPS a scoped AWS identity that can upload and inspect objects in that exact prefix.
Backups are uploaded with SSE-S3 encryption; the runner checks the owner and the
remote object's encryption before refreshing the backup marker. Install the AWS CLI
and PostgreSQL client tools on the VPS first.

Run the backup once and inspect the service result:

```bash
systemctl start jarvis-backup.service
systemctl status jarvis-backup.service --no-pager -l
```

For a restore rehearsal, download a selected backup from the configured S3 prefix
to the VPS, verify its checksum sidecar, ensure the `jarvis_restore_*` database is
empty, install pgvector in it as the database administrator, and provision
`JARVIS_RESTORE_SERVICE=jarvis_restore` in `/etc/jarvis/jarvis.env`. Add the
selected full backup path temporarily as `JARVIS_RESTORE_FILE` in that same
root-only file, then run:

```bash
systemctl daemon-reload
systemctl start jarvis-restore.service
systemctl status jarvis-restore.service --no-pager -l
```

Remove `JARVIS_RESTORE_FILE` from the environment file after the rehearsal so a
later service start cannot replay it.

The restore command refuses a production database name, refuses a non-empty target,
checks the dump checksum, restores transactionally, verifies schema version 16 and
the signed audit chain, and only then refreshes the recovery marker. The backup and
restore rehearsal are separate operations; a successful dump alone never counts as
a successful recovery test. The audit archive worker uses the configured
Object-Lock bucket and verifies a retained receipt before advancing its cursor.

## Important: preserve the current SQLite data

The current single-VPS deployment has been running on SQLite. Setting a PostgreSQL
DSN without first migrating the data would make JARVIS start against a different
database and could make existing users, records, approvals and conversations appear
to be missing. Do not change `JARVIS_DATABASE_URL` or set
`JARVIS_REQUIRE_POSTGRES=1` until a verified SQLite-to-PostgreSQL migration has
been completed and the row counts and audit history have been reconciled.

The repository includes `migrate_sqlite_to_postgres.py` for a guarded,
one-time migration into a **fresh, empty PostgreSQL database** on the same VPS.
It checks the SQLite integrity and foreign keys, requires the latest schema,
copies business data in dependency order, verifies row counts and per-table SHA-256
digests, resets PostgreSQL identity sequences, verifies the signed audit chain and
creates a private SQLite backup. It intentionally does not copy browser sessions,
login throttles or in-flight OIDC states; users must sign in again.

Before migration, install PostgreSQL 16 and pgvector on the existing VPS, create a
restricted application role and a brand-new database, and install the vector
extension as the database administrator. Stop JARVIS so SQLite has no writers.
Load the database DSN into the root shell without printing it, then run the script
from the deployed release:

```bash
set -a
. /etc/jarvis/jarvis.env
set +a
/opt/jarvis/venv/bin/python /opt/jarvis/app/migrate_sqlite_to_postgres.py \
  --source /var/lib/jarvis/jarvis.db \
  --backup /opt/jarvis/backups/pre-postgres-migration.db \
  --source-quiesced --sign-audit-baseline
```

Use `--sign-audit-baseline` only when the existing audit history has no signatures.
It signs the existing rows once as an activation baseline. This establishes integrity
from that baseline forward; it does not prove historical records were unmodified
before the baseline was created. The command refuses to overwrite a partial or
already-signed chain. Keep the SQLite backup until PostgreSQL data and application
login have been verified. Only then set `JARVIS_REQUIRE_POSTGRES=1`, restart JARVIS,
and verify the PostgreSQL-backed application before enabling production actions.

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
