#!/usr/bin/env bash
# Production PostgreSQL backup and non-destructive restore rehearsal.
set -Eeuo pipefail
umask 077

APP_DIR="${JARVIS_APP_DIR:-/opt/jarvis/app}"
PYTHON="${JARVIS_PYTHON:-/opt/jarvis/venv/bin/python}"
BACKUP_DIR="${JARVIS_BACKUP_DIR:-/var/lib/jarvis-backups}"
PGSERVICEFILE="${PGSERVICEFILE:-/etc/jarvis/pg_service.conf}"
PGPASSFILE="${PGPASSFILE:-/etc/jarvis/pgpass}"
export PGSERVICEFILE PGPASSFILE

mark() {
    local path="$1" status="$2"
    [[ -n "$path" ]] || return 0
    mkdir -p "$(dirname "$path")"
    PYTHONPATH="$APP_DIR" "$PYTHON" - "$path" "$status" <<'PY'
import sys
from runtime_health import heartbeat
heartbeat(sys.argv[1], sys.argv[2])
PY
}

fail_marker=""
on_error() {
    local code=$?
    trap - ERR
    if [[ -n "$fail_marker" ]]; then mark "$fail_marker" failed || true; fi
    exit "$code"
}
trap on_error ERR

db_name() {
    psql -X -v ON_ERROR_STOP=1 "service=$1" -Atqc 'SELECT current_database()'
}

backup() {
    local service="${JARVIS_BACKUP_SERVICE:-}"
    local owner="${JARVIS_BACKUP_S3_OWNER:-}"
    local remote="${JARVIS_BACKUP_S3_URI:-}"
    fail_marker="${JARVIS_BACKUP_STATUS_FILE:-}"
    [[ -n "$service" ]] || { echo 'JARVIS_BACKUP_SERVICE is required' >&2; return 2; }
    [[ -n "$remote" && "$remote" == s3://* ]] || { echo 'Set JARVIS_BACKUP_S3_URI to an off-host S3 backup prefix' >&2; return 2; }
    [[ "$owner" =~ ^[0-9]{12}$ ]] || { echo 'JARVIS_BACKUP_S3_OWNER must be the 12-digit AWS account ID' >&2; return 2; }
    local name
    name="$(db_name "$service")"
    [[ "$name" == jarvis_prod_* ]] || { echo 'Backup is allowed only from a jarvis_prod_* database' >&2; return 2; }
    command -v pg_dump >/dev/null
    command -v pg_restore >/dev/null
    command -v aws >/dev/null
    mkdir -p "$BACKUP_DIR"
    chmod 0700 "$BACKUP_DIR"
    local stamp target temporary digest remote_object bucket key encryption
    stamp="$(date -u +%Y%m%dT%H%M%SZ)"
    target="$BACKUP_DIR/jarvis-$stamp.dump"
    [[ ! -e "$target" && ! -e "$target.sha256" ]] || { echo 'Backup filename already exists' >&2; return 2; }
    temporary="$(mktemp "$BACKUP_DIR/.jarvis-backup.XXXXXXXX")"
    trap 'rm -f -- "$temporary" "${temporary}.sha256"' RETURN
    pg_dump --format=custom --no-owner --no-privileges --dbname="service=$service" --file="$temporary"
    pg_restore --list "$temporary" >/dev/null
    digest="$(sha256sum "$temporary" | awk '{print $1}')"
    printf '%s  %s\n' "$digest" "$(basename "$target")" > "${temporary}.sha256"
    chmod 0600 "$temporary" "${temporary}.sha256"
    mv -- "$temporary" "$target"
    mv -- "${temporary}.sha256" "$target.sha256"
    (cd "$BACKUP_DIR" && sha256sum -c "$(basename "$target").sha256")

    remote_object="${remote%/}/$(basename "$target")"
    bucket="$(python3 - "$remote" <<'PY'
import sys
from urllib.parse import urlsplit
p=urlsplit(sys.argv[1])
if p.scheme != 's3' or not p.netloc:
    raise SystemExit('Invalid S3 backup URI')
print(p.netloc)
PY
)"
    key="$(python3 - "$remote_object" <<'PY'
import sys
from urllib.parse import urlsplit
print(urlsplit(sys.argv[1]).path.lstrip('/'))
PY
)"
    # Verify bucket ownership before transferring any database content.
    aws s3api get-bucket-location --bucket "$bucket" --expected-bucket-owner "$owner" >/dev/null
    aws s3 cp "$target" "$remote_object" --only-show-errors --sse AES256
    encryption="$(aws s3api head-object --bucket "$bucket" --key "$key" --expected-bucket-owner "$owner" --query ServerSideEncryption --output text)"
    [[ "$encryption" == AES256 ]] || { echo 'Remote backup encryption could not be verified' >&2; return 1; }
    aws s3 cp "$target.sha256" "$remote_object.sha256" --only-show-errors --sse AES256
    mark "$fail_marker" ok
    fail_marker=""
    echo "Backup verified locally and in S3: $remote_object"
}

restore() {
    local file="${1:-${JARVIS_RESTORE_FILE:-}}"
    local service="${JARVIS_RESTORE_SERVICE:-}"
    fail_marker="${JARVIS_RECOVERY_STATUS_FILE:-}"
    [[ -n "$file" && -f "$file" && ! -L "$file" ]] || { echo 'Provide a regular backup file' >&2; return 2; }
    [[ -n "$service" ]] || { echo 'JARVIS_RESTORE_SERVICE is required' >&2; return 2; }
    local name
    name="$(db_name "$service")"
    [[ "$name" == jarvis_restore_* ]] || { echo 'Restore rehearsal requires a jarvis_restore_* database; production databases are refused' >&2; return 2; }
    [[ -f "$file.sha256" && ! -L "$file.sha256" ]] || { echo 'Backup checksum file is missing' >&2; return 2; }
    (cd "$(dirname "$file")" && sha256sum -c "$(basename "$file").sha256")
    local tables
    tables="$(psql -X -v ON_ERROR_STOP=1 "service=$service" -Atqc \
        "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'")"
    [[ "$tables" == 0 ]] || { echo 'Restore target must be empty; no existing tables will be overwritten' >&2; return 2; }
    psql -X -v ON_ERROR_STOP=1 "service=$service" -Atqc "SELECT '[1,2]'::vector" >/dev/null
    local list_file
    list_file="$(mktemp "$BACKUP_DIR/.jarvis-restore-list.XXXXXXXX")"
    trap 'rm -f -- "$list_file"' RETURN
    pg_restore --list "$file" | sed -E '/EXTENSION - vector /s/^/;/' > "$list_file"
    pg_restore --exit-on-error --single-transaction --no-owner --no-privileges \
        --use-list="$list_file" --dbname="service=$service" "$file"
    psql -X -v ON_ERROR_STOP=1 "service=$service" -Atqc \
        "SELECT max(version) FROM schema_migrations" >/dev/null

    JARVIS_DATABASE_URL="service=$service" PYTHONPATH="$APP_DIR" "$PYTHON" - <<'PY'
import app
import audit_integrity
with app.db() as db:
    status = audit_integrity.verify(db)
    if status.get('status') != 'verified':
        raise SystemExit('Restored audit chain did not verify')
    versions = [row[0] for row in db.execute('SELECT version FROM schema_migrations ORDER BY version')]
    if not versions or versions[-1] != 16:
        raise SystemExit('Restored schema is not at the expected migration version')
print('Restore rehearsal: schema and signed audit chain verified.')
PY
    mark "$fail_marker" ok
    fail_marker=""
    echo "Restore rehearsal verified in $name. Production database was not modified."
}

case "${1:-}" in
    backup) [[ $# -eq 1 ]]; backup ;;
    restore) [[ $# -le 2 ]]; restore "${2:-${JARVIS_RESTORE_FILE:-}}" ;;
    *) echo 'Usage: production-db.sh backup | restore /path/to/backup.dump' >&2; exit 2 ;;
esac
