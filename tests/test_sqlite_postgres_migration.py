"""Live migration test against a fresh disposable PostgreSQL database."""
import os
import sqlite3

import pytest


def test_verified_sqlite_to_postgres_migration(tmp_path, monkeypatch):
    dsn = os.getenv("JARVIS_TEST_MIGRATION_URL")
    if not dsn:
        pytest.skip("Fresh disposable PostgreSQL migration DSN not supplied")

    monkeypatch.delenv("JARVIS_DATABASE_URL", raising=False)
    monkeypatch.delenv("CREDENTIALS_DIRECTORY", raising=False)
    monkeypatch.delenv("JARVIS_AUDIT_HMAC_KEY", raising=False)

    import app
    from fastapi.testclient import TestClient

    source_path = tmp_path / "jarvis-source.db"
    backup_path = tmp_path / "jarvis-source-backup.db"
    monkeypatch.setattr(app, "DB", str(source_path))
    app.bootstrap("admin@migration.test", "fixture-migration-password-1234")
    app.bootstrap("staff@migration.test", "fixture-staff-password-1234", "employee")

    with app.db() as db:
        record_id = db.execute(
            "INSERT INTO records(kind,name,status,notes,created) VALUES(?,?,?,?,?)",
            ("projects", "Migration fixture", "open", "preserve this row", app.now()),
        ).lastrowid
        document_id = db.execute(
            "INSERT INTO documents(title,body,visibility,created) VALUES(?,?,?,?)",
            ("Migration manual", "Preserve this document body.", "staff", app.now()),
        ).lastrowid
        db.execute(
            "INSERT INTO conversations(owner,title,created) VALUES(?,?,?)",
            (1, "Migration conversation", app.now()),
        )
        db.execute(
            "INSERT INTO sessions(token,user_id,csrf,expires) VALUES(?,?,?,?)",
            ("legacy-session-digest", 1, "legacy-csrf", 9999999999),
        )
        app.audit(db, 1, "migration.fixture", {"record_id": record_id, "document_id": document_id})

    monkeypatch.setenv("JARVIS_AUDIT_HMAC_KEY", "migration-baseline-key-" + "x" * 32)
    from migrate_sqlite_to_postgres import migrate_database

    result = migrate_database(
        source_path, backup_path, dsn,
        source_quiesced=True, sign_audit_baseline=True,
    )
    assert result["status"] == "verified"
    assert result["sessions_revoked"] is True
    assert result["imported_rows"]["users"] == 2
    assert result["imported_rows"]["records"] == 1
    assert result["imported_rows"]["documents"] == 1
    assert result["audit"]["status"] == "verified"
    assert backup_path.is_file()
    assert sqlite3.connect(backup_path).execute("PRAGMA integrity_check").fetchone()[0] == "ok"

    import psycopg
    from psycopg.rows import dict_row
    import audit_integrity
    from persistence import Postgres

    with psycopg.connect(dsn, row_factory=dict_row) as connection:
        assert connection.execute("SELECT email FROM users ORDER BY id").fetchall() == [
            {"email": "admin@migration.test"}, {"email": "staff@migration.test"},
        ]
        assert connection.execute("SELECT name FROM records WHERE id=%s", (record_id,)).fetchone()["name"] == "Migration fixture"
        assert connection.execute("SELECT body FROM documents WHERE id=%s", (document_id,)).fetchone()["body"] == "Preserve this document body."
        assert connection.execute("SELECT count(*) AS n FROM sessions").fetchone()["n"] == 0
        assert audit_integrity.verify(Postgres(connection))["status"] == "verified"
        inserted = connection.execute(
            "INSERT INTO records(kind,name,status,notes,created) VALUES(%s,%s,%s,%s,%s) RETURNING id",
            ("projects", "After migration", "open", "", "test"),
        ).fetchone()["id"]
        assert inserted > record_id


def test_migration_refuses_to_run_without_quiesced_source(tmp_path):
    from migrate_sqlite_to_postgres import migrate_database

    source = tmp_path / "not-opened.db"
    source.touch()
    with pytest.raises(ValueError, match="Stop the JARVIS service"):
        migrate_database(source, tmp_path / "backup.db", "postgresql://not-used",
                         source_quiesced=False)
