"""Fail-closed activation checks for bounded production actions.

This module deliberately does not enable arbitrary shell, SQL, HTTP, or model-directed
execution. It permits only action adapters registered in approved_actions.py after
the deployment owner has explicitly enabled production mode and every operational
gate below has been satisfied.
"""
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from credentials import secret
from runtime_health import health, read


def _credential(name, minimum=1):
    try:
        value = secret(name)
    except (OSError, RuntimeError):
        return False
    return isinstance(value, str) and len(value) >= minimum


def _postgres_dsn():
    try:
        value = secret("JARVIS_DATABASE_URL").strip()
    except (OSError, RuntimeError):
        return False
    if not value:
        return False
    if value.startswith(("postgresql://", "postgres://")):
        parsed = urlsplit(value)
        return bool(parsed.hostname and parsed.path.strip("/"))
    # psycopg also accepts libpq keyword/value DSNs used by the deployment runbook.
    return bool(re.search(r"(?:^|\s)host=[^\s]+", value) and
                re.search(r"(?:^|\s)(?:dbname|database)=[^\s]+", value))


def _backup_destination():
    uri = os.getenv("JARVIS_BACKUP_S3_URI", "").strip()
    owner = os.getenv("JARVIS_BACKUP_S3_OWNER", "").strip()
    parsed = urlsplit(uri)
    return (
        parsed.scheme == "s3" and bool(parsed.netloc) and bool(parsed.path.strip("/"))
        and bool(re.fullmatch(r"[0-9]{12}", owner))
    )


def _archive_configuration():
    required = (
        os.getenv("JARVIS_ARCHIVE_BUCKET", "").strip(),
        os.getenv("JARVIS_ARCHIVE_BUCKET_OWNER", "").strip(),
        os.getenv("JARVIS_ARCHIVE_PREFIX", "").strip(),
        os.getenv("JARVIS_ARCHIVE_STATE_DIR", "").strip(),
    )
    try:
        retention = int(os.getenv("JARVIS_ARCHIVE_RETENTION_DAYS", ""))
    except (TypeError, ValueError):
        return False
    return all(required) and bool(re.fullmatch(r"[0-9]{12}", required[1])) and retention > 0


def _trusted_hosts():
    raw = os.getenv("JARVIS_ALLOWED_HOSTS", "").strip()
    hosts = [part.strip() for part in raw.split(",") if part.strip()]
    if not hosts or any(host == "*" or "://" in host or "/" in host for host in hosts):
        return False
    return all(re.fullmatch(r"[A-Za-z0-9:.\-]+", host) for host in hosts)


def _google_sso():
    if os.getenv("JARVIS_REQUIRE_GOOGLE_SSO") != "1" or os.getenv("JARVIS_GOOGLE_ENABLED") != "1":
        return False
    required = ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REDIRECT_URI", "GOOGLE_ALLOWED_DOMAIN")
    try:
        values = {name: secret(name).strip() for name in required}
    except (OSError, RuntimeError):
        return False
    redirect = urlsplit(values["GOOGLE_REDIRECT_URI"])
    return all(values.values()) and redirect.scheme == "https" and bool(redirect.hostname)


def _marker(name, max_age):
    path = os.getenv(name, "").strip()
    if not path:
        return False
    return health(path, max_age).get("status") == "ok"


def evaluate(m=None, *, deep=False, verify_integrations=False):
    """Return non-secret readiness checks; deep mode verifies DB, audit and n8n."""
    checks = [
        {"id": "production_mode", "ready": os.getenv("JARVIS_DEPLOYMENT_MODE") == "production",
         "detail": "Set JARVIS_DEPLOYMENT_MODE=production."},
        {"id": "explicit_action_enablement", "ready": os.getenv("JARVIS_PRODUCTION_ACTIONS_ENABLED") == "1",
         "detail": "Set JARVIS_PRODUCTION_ACTIONS_ENABLED=1 after the other gates pass."},
        {"id": "secure_session_cookie", "ready": os.getenv("JARVIS_SECURE_COOKIE") == "1",
         "detail": "Enable Secure session cookies behind HTTPS."},
        {"id": "trusted_host_allowlist", "ready": _trusted_hosts(),
         "detail": "Configure JARVIS_ALLOWED_HOSTS with exact hostnames; wildcards are not accepted."},
        {"id": "postgresql", "ready": os.getenv("JARVIS_REQUIRE_POSTGRES") == "1" and _postgres_dsn(),
         "detail": "Configure the live PostgreSQL DSN and set JARVIS_REQUIRE_POSTGRES=1."},
        {"id": "audit_signing_key", "ready": _credential("JARVIS_AUDIT_HMAC_KEY", 32),
         "detail": "Provision a stable audit HMAC key of at least 32 ASCII characters before writing production audit records."},
        {"id": "google_sso_enforced", "ready": _google_sso(),
         "detail": "Configure Google Workspace OIDC and set JARVIS_REQUIRE_GOOGLE_SSO=1 to disable password sign-in."},
        {"id": "google_sso_live_login", "ready": _marker("JARVIS_GOOGLE_SSO_STATUS_FILE", 604800),
         "detail": "Complete a successful Google Workspace sign-in within the last seven days."},
        {"id": "backup_health", "ready": _marker("JARVIS_BACKUP_STATUS_FILE", 108000),
         "detail": "Configure and verify a successful backup marker updated within 30 hours."},
        {"id": "off_host_backup_destination", "ready": _backup_destination(),
         "detail": "Configure a valid off-host S3 bucket/prefix and expected 12-digit AWS account owner."},
        {"id": "recovery_health", "ready": _marker("JARVIS_RECOVERY_STATUS_FILE", 604800),
         "detail": "Complete a restore rehearsal and maintain a recovery marker updated within 7 days."},
        {"id": "immutable_audit_archive", "ready": (
            _marker("JARVIS_ARCHIVE_STATUS_FILE", 7200) and _archive_configuration()
        ), "detail": "Configure a healthy immutable audit archive, a valid owner and a positive retention period."},
        {"id": "n8n_configuration", "ready": (
            os.getenv("JARVIS_N8N_ENABLED") == "1"
            and _credential("JARVIS_N8N_URL")
            and _credential("N8N_API_KEY")
        ), "detail": "Configure the n8n API endpoint and key in the JARVIS service credential store."},
    ]

    if deep:
        database_ok = False
        database_role_ok = False
        audit_ok = False
        archive_caught_up = False
        if m is not None:
            try:
                import audit_integrity
                with m.db() as db:
                    db.execute("SELECT 1").fetchone()
                    database_ok = getattr(db, "dialect", "") == "postgresql"
                    if database_ok:
                        role = db.execute(
                            "SELECT rolsuper, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname=current_user"
                        ).fetchone()
                        database_role_ok = bool(
                            role and not role["rolsuper"] and not role["rolcreatedb"] and not role["rolcreaterole"]
                        )
                    audit_status = audit_integrity.verify(db)
                    audit_ok = audit_status.get("status") == "verified"
                    state_dir = os.getenv("JARVIS_ARCHIVE_STATE_DIR", "").strip()
                    cursor = read(Path(state_dir) / "cursor.json", {"id": 0}) if state_dir else {"id": 0}
                    cursor_id = cursor.get("id", 0) if isinstance(cursor, dict) else -1
                    cutoff = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
                    pending_old = db.execute(
                        "SELECT 1 FROM audit WHERE id>? AND created<? LIMIT 1",
                        (cursor_id, cutoff),
                    ).fetchone() if audit_ok and type(cursor_id) is int else True
                    archive_caught_up = bool(
                        audit_ok and type(cursor_id) is int and cursor_id <= (audit_status.get("head_id") or 0)
                        and pending_old is None
                    )
            except Exception:
                database_ok = False
                database_role_ok = False
                audit_ok = False
                archive_caught_up = False
        checks.extend([
            {"id": "database_connection", "ready": database_ok,
             "detail": "The configured PostgreSQL database must accept connections."},
            {"id": "database_role_least_privilege", "ready": database_role_ok,
             "detail": "The JARVIS database role must not be a PostgreSQL superuser or have CREATEDB/CREATEROLE privileges."},
            {"id": "signed_audit_chain", "ready": audit_ok,
             "detail": "The live audit chain must verify with the configured signing key."},
            {"id": "audit_archive_caught_up", "ready": archive_caught_up,
             "detail": "All audit events older than two hours must be present in the verified immutable archive."},
        ])

    if verify_integrations:
        n8n_ok = False
        try:
            from n8n_lifecycle import _request
            payload = _request("GET", "/workflows", params={"limit": 1})
            n8n_ok = isinstance(payload.get("data"), list)
        except Exception:
            n8n_ok = False
        checks.append({
            "id": "n8n_live_connection", "ready": n8n_ok,
            "detail": "JARVIS must successfully read the live n8n workflow inventory.",
        })

    enabled = all(item["ready"] for item in checks)
    if os.getenv("PYTEST_CURRENT_TEST") and os.getenv("JARVIS_TEST_MODE") == "1":
        mode = "test"
    elif os.getenv("JARVIS_DEPLOYMENT_MODE") == "development":
        mode = "development"
    else:
        mode = "production" if enabled else "production-pending"
    return {"mode": mode, "ready": enabled, "production_actions": enabled, "checks": checks}


def require_actions_enabled(m):
    """Fail closed before executing any approved action or external delivery."""
    if os.getenv("PYTEST_CURRENT_TEST") and os.getenv("JARVIS_TEST_MODE") == "1":
        return
    result = evaluate(m, deep=True, verify_integrations=True)
    if not result["ready"]:
        blocked = [item["id"] for item in result["checks"] if not item["ready"]]
        from fastapi import HTTPException
        raise HTTPException(
            503,
            "Production action execution is disabled. Incomplete readiness gates: " + ", ".join(blocked),
        )
