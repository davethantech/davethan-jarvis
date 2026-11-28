#!/usr/bin/env bash
set -euo pipefail
umask 077

if [[ ${JARVIS_STAGING_CONFIRM:-} != isolated || -z ${PGSERVICE:-} ]]; then
    echo 'Set JARVIS_STAGING_CONFIRM=isolated and use a staging-only PostgreSQL service.' >&2
    exit 2
fi
[[ $# -eq 2 && -n $2 ]]
name=$(psql -X -At -v ON_ERROR_STOP=1 -c 'SELECT current_database()')
case $name in
    jarvis_staging_*) ;;
    *) echo 'The connected database must use the jarvis_staging_ prefix.' >&2; exit 2 ;;
esac

case $1 in
    backup)
        temporary=$(mktemp "${2}.XXXXXXXX")
        trap 'rm -f -- "$temporary"' EXIT
        pg_dump --format=custom --file="$temporary"
        # Publish atomically and refuse to overwrite an existing backup.
        ln -- "$temporary" "$2"
        if [[ -n ${JARVIS_BACKUP_STATUS_FILE:-} ]]; then
            marker=$(mktemp "${JARVIS_BACKUP_STATUS_FILE}.XXXXXXXX")
            trap 'rm -f -- "$temporary" "$marker"' EXIT
            printf '{"status":"ok","seen":%s}\n' "$(date +%s)" > "$marker"
            mv -Tf -- "$marker" "$JARVIS_BACKUP_STATUS_FILE"
        fi
        ;;
    restore)
        [[ $name == jarvis_staging_restore_* && -f $2 && ! -L $2 ]]
        [[ $(psql -X -At -v ON_ERROR_STOP=1 -c "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'") == 0 ]]
        pg_restore --exit-on-error --single-transaction --no-owner --no-privileges \
            --dbname="service=$PGSERVICE" "$2"
        psql -X -At -v ON_ERROR_STOP=1 -c "SELECT count(*) FROM schema_migrations; SELECT '[1,2]'::vector" >/dev/null
        if [[ -n ${JARVIS_RECOVERY_STATUS_FILE:-} ]]; then
            marker=$(mktemp "${JARVIS_RECOVERY_STATUS_FILE}.XXXXXXXX")
            trap 'rm -f -- "$marker"' EXIT
            printf '{"status":"ok","seen":%s}\n' "$(date +%s)" > "$marker"
            mv -Tf -- "$marker" "$JARVIS_RECOVERY_STATUS_FILE"
        fi
        ;;
    *) echo 'Usage: staging-db.sh backup FILE | restore FILE' >&2; exit 2 ;;
esac
