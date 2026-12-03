"""Fail-closed production readiness checks for governed external actions.

The production profile enables only the explicitly implemented, reviewed action
adapters. It never enables arbitrary shell, code, database, or unrestricted AI
execution.
"""
import os
from urllib.parse import urlsplit

from credentials import secret


def _secret(name):
    try:
        return secret(name).strip()
    except (OSError, RuntimeError):
        return ""


def _flag(name):
    return os.getenv(name, "") == "1"


def _check(key, label, ok, detail):
    return {"key": key, "label": label, "ok": bool(ok), "detail": detail}


def assess(m, *, verify_n8n=False):
    """Return non-secret production gates and whether governed n8n writes may run."""
    checks = []

    mode = os.getenv("JARVIS_DEPLOYMENT_MODE", "production-pending").strip().lower()
    checks.append(_check(
        "deployment_mode", "Production deployment profile", mode == "production",
        "Set JARVIS_DEPLOYMENT_MODE=production after the production host is prepared."
        if mode != "production" else "Production profile selected."
    ))

    secure_cookie = _flag("JARVIS_SECURE_COOKIE")
    checks.append(_check(
        "secure_cookie", "Secure session cookies", secure_cookie,
        "Set JARVIS_SECURE_COOKIE=1 behind the HTTPS reverse proxy."
    ))

    allowed_hosts = [x.strip() for x in os.getenv("JARVIS_ALLOWED_HOSTS", "").split(",") if x.strip()]
    host_ok = "jarvis.davethan.tech" in allowed_hosts and "*" not in allowed_hosts
    checks.append(_check(
        "trusted_hosts", "Restricted host allow-list", host_ok,
        "Set JARVIS_ALLOWED_HOSTS to the exact public hostnames; wildcard hosts are not accepted."
    ))

    dsn = _secret("JARVIS_DATABASE_URL")
    postgres_configured = dsn.startswith(("postgresql://", "postgres://")) and _flag("JARVIS_REQUIRE_POSTGRES")
    postgres_connected = False
    if postgres_configured:
        try:
            with m.db() as db:
                db.execute("SELECT 1").fetchone()
                postgres_connected = getattr(db, "dialect", "") == "postgresql"
        except Exception:
            postgres_connected = False
    checks.append(_check(
        "postgresql", "Connected PostgreSQL database", postgres_connected,
        "Configure JARVIS_DATABASE_URL, set JARVIS_REQUIRE_POSTGRES=1, and verify the application connects to PostgreSQL."
    ))

    audit_key = _secret("JARVIS_AUDIT_HMAC_KEY")
    audit_ok = len(audit_key) >= 32 and audit_key.isascii()
    checks.append(_check(
        "audit_signing", "Keyed audit integrity", audit_ok,
        "Provision a stable JARVIS_AUDIT_HMAC_KEY of at least 32 ASCII characters and preserve its recovery keyring."
    ))

    google_required = ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REDIRECT_URI", "GOOGLE_ALLOWED_DOMAIN")
    google_values = {name: _secret(name) for name in google_required}
    try:
        redirect = urlsplit(google_values["GOOGLE_REDIRECT_URI"])
    except ValueError:
        redirect = urlsplit("")
    sso_ok = (
        _flag("JARVIS_GOOGLE_ENABLED")
        and all(google_values.values())
        and redirect.scheme == "https"
        and bool(redirect.hostname)
    )
    checks.append(_check(
        "workspace_sso", "Google Workspace SSO", sso_ok,
        "Configure the Workspace OIDC client, approved domain and exact HTTPS callback."
    ))

    mfa_ok = _flag("JARVIS_SSO_MFA_ENFORCED")
    checks.append(_check(
        "workspace_mfa", "Workspace MFA policy", mfa_ok,
        "Verify and enforce MFA in the Workspace identity policy, then set JARVIS_SSO_MFA_ENFORCED=1."
    ))

    local_login_disabled = os.getenv("JARVIS_LOCAL_LOGIN_ENABLED", "1") == "0"
    checks.append(_check(
        "local_login", "Local password login disabled", local_login_disabled,
        "After testing Workspace SSO with recovery access, set JARVIS_LOCAL_LOGIN_ENABLED=0."
    ))

    ai_ok = _flag("JARVIS_AI_ENABLED") and bool(_secret("OPENAI_API_KEY")) and bool(_secret("OPENAI_MODEL"))
    checks.append(_check(
        "ai_provider", "AI provider configured", ai_ok,
        "Configure an approved model, OPENAI_API_KEY and JARVIS_AI_ENABLED=1."
    ))

    tools_ok = _flag("JARVIS_TOOL_CALLING_ENABLED")
    checks.append(_check(
        "tool_calling", "Bounded conversational tools enabled", tools_ok,
        "Set JARVIS_TOOL_CALLING_ENABLED=1 only after approving the selected model and its data policy."
    ))

    n8n_url = _secret("JARVIS_N8N_URL")
    n8n_key = _secret("N8N_API_KEY")
    try:
        parsed_n8n = urlsplit(n8n_url)
        loopback = parsed_n8n.hostname in {"127.0.0.1", "localhost", "::1"}
    except ValueError:
        parsed_n8n = urlsplit("")
        loopback = False
    n8n_configured = (
        _flag("JARVIS_N8N_ENABLED") and bool(n8n_key) and bool(parsed_n8n.hostname)
        and parsed_n8n.scheme in {"https", "http"}
        and (parsed_n8n.scheme == "https" or loopback)
    )
    checks.append(_check(
        "n8n_configuration", "n8n API configuration", n8n_configured,
        "Configure JARVIS_N8N_ENABLED=1, the n8n API URL and its service API key."
    ))

    n8n_instance_reviewed = _flag("JARVIS_N8N_INSTANCE_REVIEWED")
    checks.append(_check(
        "n8n_instance", "n8n production configuration reviewed", n8n_instance_reviewed,
        "Review n8n's encryption key, persistent storage, exposure, backup and restore configuration; then set JARVIS_N8N_INSTANCE_REVIEWED=1."
    ))

    node_policy_reviewed = _flag("JARVIS_N8N_NODE_POLICY_REVIEWED")
    checks.append(_check(
        "n8n_node_policy", "n8n node and credential policy reviewed", node_policy_reviewed,
        "Review the permitted node types and credential scopes. The current default-deny list excludes external-service, code, shell, database and file nodes; then set JARVIS_N8N_NODE_POLICY_REVIEWED=1."
    ))

    write_scopes_ok = _flag("JARVIS_N8N_WRITE_SCOPES_VERIFIED")
    checks.append(_check(
        "n8n_write_scopes", "n8n write permissions verified", write_scopes_ok,
        "Verify the dedicated API key has only the required workflow create/read/update/activate and execution read scopes, then attest with JARVIS_N8N_WRITE_SCOPES_VERIFIED=1."
    ))

    checks.append(_check(
        "host_security", "Host security review", _flag("JARVIS_PRODUCTION_HOST_REVIEWED"),
        "Complete the host, firewall, TLS, systemd, storage and secret-lifecycle review; then set JARVIS_PRODUCTION_HOST_REVIEWED=1."
    ))
    checks.append(_check(
        "backup_restore", "Backup and restore acceptance", _flag("JARVIS_PRODUCTION_BACKUP_RESTORE_VERIFIED"),
        "Complete an isolated database and n8n restore rehearsal; then set JARVIS_PRODUCTION_BACKUP_RESTORE_VERIFIED=1."
    ))
    checks.append(_check(
        "monitoring", "Independent monitoring and alerting", _flag("JARVIS_PRODUCTION_MONITORING_CONFIGURED"),
        "Configure external uptime, service, backup and failure alerts; then set JARVIS_PRODUCTION_MONITORING_CONFIGURED=1."
    ))
    checks.append(_check(
        "action_policy", "Action policy review", _flag("JARVIS_PRODUCTION_ACTION_POLICY_REVIEWED"),
        "Approve the exact external action types, destinations, credentials and rollback procedure; then set JARVIS_PRODUCTION_ACTION_POLICY_REVIEWED=1."
    ))

    configured_ready = all(item["ok"] for item in checks)
    n8n_connection = {"ok": False, "detail": "Not checked on this request."}
    if verify_n8n:
        if n8n_configured:
            try:
                from integrations import n8n_status
                workflows = n8n_status()
                n8n_connection = {
                    "ok": True,
                    "detail": f"Connected; read {len(workflows)} workflow(s)."
                }
            except Exception:
                n8n_connection = {
                    "ok": False,
                    "detail": "n8n API connection failed. Check the integration status and service credentials."
                }
        else:
            n8n_connection = {
                "ok": False,
                "detail": "n8n is not configured; a live connection cannot be verified."
            }

    ready = configured_ready and verify_n8n and n8n_connection["ok"]
    blockers = [item["key"] for item in checks if not item["ok"]]
    if verify_n8n and not n8n_connection["ok"]:
        blockers.append("n8n_connection")
    return {
        "mode": mode if mode in {"production", "production-pending", "development"} else "invalid",
        "status": "ready" if ready else "blocked",
        "configured_ready": configured_ready,
        "production_actions": ready,
        "governed_action_scope": "n8n workflow lifecycle only; independent approval and manager execution required",
        "unrestricted_actions_supported": False,
        "checks": checks,
        "n8n_connection": n8n_connection,
        "blockers": blockers,
    }


def require_governed_actions(m):
    try:
        result = assess(m, verify_n8n=True)
    except Exception as error:
        raise RuntimeError("Production action readiness could not be verified; execution is locked.") from error
    if not result["production_actions"]:
        raise RuntimeError("Production action readiness is blocked: " + ", ".join(result["blockers"]))
    return result


def install(m):
    from fastapi import Depends

    @m.app.get("/api/operations/readiness")
    def production_readiness(user=Depends(m.perm("manage"))):
        return assess(m, verify_n8n=True)
