"""One-time, verified SQLite-to-PostgreSQL migration for a quiesced JARVIS instance.

The target must be a newly created, empty PostgreSQL database with pgvector installed.
Existing browser sessions, login throttles and pending OIDC states are intentionally
not migrated; users must sign in again after the database switch.
"""
import argparse
import base64
from datetime import date, datetime
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import sqlite3

from credentials import secret
from persistence import ID_TABLES, MIGRATIONS, Postgres, migrate


TABLE_ORDER = (
    "users", "records", "audit", "documents", "approvals", "messages",
    "workflow_runs", "agent_profiles", "oidc_links", "agent_runs",
    "conversations", "conversation_turns", "scheduled_reports", "workflow_events",
    "agent_tasks", "audit_signatures", "audit_chain", "agent_jobs",
    "provider_daily_budget", "workflow_deliveries", "observation_rate",
    "knowledge_operations", "assistant_preferences", "desktop_requests",
    "assistant_screen_limits", "voice_leases", "voice_budget", "voice_tool_calls",
    "approval_results",
)
TRANSIENT_TABLES = frozenset(("sessions", "attempts", "oidc_states"))
EXPECTED_SOURCE_TABLES = frozenset(TABLE_ORDER) | TRANSIENT_TABLES | {"schema_migrations"}


def _normalise(value):
    if isinstance(value, bytes):
        return {"__bytes_base64__": base64.b64encode(value).decode("ascii")}
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


def _row_digest(rows):
    digest = hashlib.sha256()
    count = 0
    for row in rows:
        value = {key: _normalise(item) for key, item in dict(row).items()}
        digest.update(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                 ensure_ascii=False).encode("utf-8"))
        digest.update(b"\n")
        count += 1
    return count, digest.hexdigest()


def _sqlite_table_names(source):
    return {
        row["name"] for row in source.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    }


def _sqlite_columns(source, table):
    if not table.replace("_", "").isalnum():
        raise ValueError("Unexpected SQLite table identifier")
    return [row["name"] for row in source.execute(f'PRAGMA table_info("{table}")')]


def _order_columns(source, table):
    info = list(source.execute(f'PRAGMA table_info("{table}")'))
    primary = sorted((row for row in info if row["pk"]), key=lambda row: row["pk"])
    columns = [row["name"] for row in primary]
    if not columns:
        raise ValueError(f"Table {table} has no stable primary key")
    return columns


def _ordered_select(columns, order):
    quoted = ", ".join('"' + name + '"' for name in columns)
    ordering = ", ".join('"' + name + '"' for name in order)
    return f"SELECT {quoted} FROM current_table ORDER BY {ordering}"


def _check_source(source):
    result = source.execute("PRAGMA integrity_check").fetchone()[0]
    if result != "ok":
        raise ValueError("SQLite integrity_check failed")
    violations = list(source.execute("PRAGMA foreign_key_check"))
    if violations:
        raise ValueError("SQLite foreign_key_check found violations")
    if "schema_migrations" not in _sqlite_table_names(source):
        raise ValueError("Source database has no schema_migrations table")
    versions = [row[0] for row in source.execute(
        "SELECT version FROM schema_migrations ORDER BY version"
    )]
    expected = [version for version, _ in MIGRATIONS]
    if versions != expected:
        raise ValueError(f"Source schema must be at latest version {expected[-1]}")
    tables = _sqlite_table_names(source)
    unknown = tables - EXPECTED_SOURCE_TABLES
    missing = EXPECTED_SOURCE_TABLES - tables
    if unknown or missing:
        raise ValueError(
            "Unexpected source schema; unknown tables: "
            + ", ".join(sorted(unknown))
            + "; missing tables: " + ", ".join(sorted(missing))
        )


def _backup(source, backup_path):
    destination = Path(backup_path).expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    try:
        with sqlite3.connect(destination) as target:
            source.backup(target)
            target.execute("PRAGMA wal_checkpoint(FULL)")
            if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("SQLite backup failed integrity_check")
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    os.chmod(destination, 0o600)
    return str(destination)


def _target_is_empty(connection):
    tables = [row["table_name"] for row in connection.execute(
        """SELECT table_name FROM information_schema.tables
           WHERE table_schema='public' AND table_type='BASE TABLE'"""
    )]
    if tables:
        raise ValueError(
            "PostgreSQL target is not empty. Use a newly created database; found: "
            + ", ".join(sorted(tables))
        )


def _copy_table(source, connection, table):
    columns = _sqlite_columns(source, table)
    order = _order_columns(source, table)
    source_rows = [dict(row) for row in source.execute(
        f'SELECT * FROM "{table}" ORDER BY ' + ", ".join('"' + key + '"' for key in order)
    )]
    if source_rows:
        column_sql = ", ".join('"' + column + '"' for column in columns)
        placeholders = ", ".join(["%s"] * len(columns))
        values = [tuple(row[column] for column in columns) for row in source_rows]
        if table == "audit_chain":
            # The PostgreSQL migration seeds singleton=1; copy the signed source
            # chain state into that row rather than inserting a duplicate key.
            assignments = ", ".join('"' + column + '"=%s' for column in columns if column != "singleton")
            sql = f'UPDATE "audit_chain" SET {assignments} WHERE "singleton"=%s'
            with connection.cursor() as cursor:
                for row in source_rows:
                    selected = tuple(row[column] for column in columns if column != "singleton")
                    cursor.execute(sql, selected + (row["singleton"],))
        else:
            sql = f'INSERT INTO "{table}" ({column_sql}) VALUES ({placeholders})'
            with connection.cursor() as cursor:
                cursor.executemany(sql, values)

    select_columns = ", ".join('"' + column + '"' for column in columns)
    order_sql = ", ".join('"' + key + '"' for key in order)
    target_rows = connection.execute(
        f'SELECT {select_columns} FROM "{table}" ORDER BY {order_sql}'
    )
    source_count, source_hash = _row_digest(source_rows)
    target_count, target_hash = _row_digest(target_rows)
    if (source_count, source_hash) != (target_count, target_hash):
        raise ValueError(f"Data verification failed for table {table}")
    return source_count


def migrate_database(source_path, backup_path, dsn, *, source_quiesced=False,
                     sign_audit_baseline=False):
    if not source_quiesced:
        raise ValueError("Stop the JARVIS service and pass source_quiesced=True before migration")
    source_file = Path(source_path).expanduser().resolve()
    backup_file = Path(backup_path).expanduser().resolve()
    if not source_file.is_file() or source_file == backup_file:
        raise ValueError("Provide an existing SQLite source and a different backup path")
    if not isinstance(dsn, str) or not dsn.strip():
        raise ValueError("PostgreSQL DSN is not configured")

    import audit_integrity
    import psycopg
    from psycopg.rows import dict_row

    source = sqlite3.connect(source_file, timeout=30)
    source.row_factory = sqlite3.Row
    source.execute("PRAGMA foreign_keys=ON")
    try:
        _check_source(source)
        with source:
            audit_status = audit_integrity.verify(source)
            if audit_status["status"] != "verified":
                if audit_status["status"] != "unavailable" or not sign_audit_baseline:
                    raise ValueError(
                        "Source audit chain is not verified. For a legacy unsigned chain, "
                        "review and explicitly request --sign-audit-baseline."
                    )
                audit_status = audit_integrity.bootstrap_existing(source)
                if audit_status["status"] != "verified":
                    raise ValueError("The legacy audit baseline could not be verified")

        backup = _backup(source, backup_file)
        imported = {}
        with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=5) as connection:
            _target_is_empty(connection)
            migrate(Postgres(connection))
            target_versions = [row["version"] for row in connection.execute(
                "SELECT version FROM schema_migrations ORDER BY version"
            )]
            if target_versions != [version for version, _ in MIGRATIONS]:
                raise ValueError("PostgreSQL schema migration did not reach the expected version")
            for table in TABLE_ORDER:
                imported[table] = _copy_table(source, connection, table)
            for table in TRANSIENT_TABLES:
                count = connection.execute(f'SELECT count(*) AS n FROM "{table}"').fetchone()["n"]
                if count != 0:
                    raise ValueError(f"Transient table {table} unexpectedly contains target rows")
            for table in sorted(ID_TABLES):
                connection.execute(
                    f"""SELECT setval(pg_get_serial_sequence('{table}', 'id'),
                         COALESCE(MAX(id), 1), MAX(id) IS NOT NULL) FROM "{table}" """
                )
            verified = audit_integrity.verify(Postgres(connection))
            if verified["status"] != "verified":
                raise ValueError("Imported PostgreSQL audit chain did not verify")
        return {
            "status": "verified",
            "backup": backup,
            "schema_version": max(version for version, _ in MIGRATIONS),
            "imported_rows": imported,
            "sessions_revoked": True,
            "audit": verified,
        }
    finally:
        source.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="Quiesced SQLite database path")
    parser.add_argument("--backup", required=True, help="New private backup file path")
    parser.add_argument("--source-quiesced", action="store_true",
                        help="Confirm the JARVIS service is stopped and SQLite has no writers")
    parser.add_argument("--sign-audit-baseline", action="store_true",
                        help="Sign the existing unsigned audit history once; this is not proof of pre-baseline integrity")
    arguments = parser.parse_args()
    dsn = secret("JARVIS_DATABASE_URL").strip()
    result = migrate_database(
        arguments.source, arguments.backup, dsn,
        source_quiesced=arguments.source_quiesced,
        sign_audit_baseline=arguments.sign_audit_baseline,
    )
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
