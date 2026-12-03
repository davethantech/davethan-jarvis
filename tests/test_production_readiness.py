from fastapi import HTTPException

from production_readiness import evaluate, require_actions_enabled
from test_app import clients, m


def test_production_readiness_is_pending_by_default(clients, monkeypatch):
    admin, employee = clients
    monkeypatch.delenv("JARVIS_TEST_MODE", raising=False)
    payload = evaluate(m)
    assert payload["ready"] is False
    assert payload["production_actions"] is False
    missing = {item["id"] for item in payload["checks"] if not item["ready"]}
    assert {
        "production_mode", "explicit_action_enablement", "secure_session_cookie",
        "trusted_host_allowlist", "postgresql", "audit_signing_key",
        "google_sso_enforced", "google_sso_live_login", "backup_health", "recovery_health",
        "immutable_audit_archive", "off_host_backup_destination", "n8n_configuration",
    }.issubset(missing)
    assert admin.get("/api/production/readiness").status_code == 200
    assert employee.get("/api/production/readiness").status_code == 403


def test_approved_action_execution_fails_closed_until_readiness_passes(clients, monkeypatch):
    admin, _ = clients
    monkeypatch.delenv("JARVIS_TEST_MODE", raising=False)
    monkeypatch.setenv("JARVIS_DEPLOYMENT_MODE", "production")
    response = admin.post("/api/approvals/1/execute")
    assert response.status_code == 503
    assert "Production action execution is disabled" in response.json()["detail"]


def test_local_password_login_is_disabled_when_workspace_sso_is_required(clients, monkeypatch):
    admin, _ = clients
    monkeypatch.setenv("JARVIS_REQUIRE_GOOGLE_SSO", "1")
    response = admin.post("/api/login", json={
        "email": "admin@test.invalid", "password": "very-long-test-password",
    })
    assert response.status_code == 403
    assert "Google Workspace" in response.json()["detail"]


def test_readiness_health_never_labels_runtime_as_isolated(clients):
    response = clients[0].get("/api/health")
    assert response.status_code == 200
    assert "isolated" not in response.json()["mode"]



def test_unsigned_legacy_audit_can_be_signed_once_as_activation_baseline(clients, monkeypatch):
    import audit_integrity

    monkeypatch.setenv("JARVIS_AUDIT_HMAC_KEY", "fixture-audit-key-" + "x" * 32)
    with m.db() as db:
        result = audit_integrity.bootstrap_existing(db)
        assert result["status"] == "verified"
        assert result["verified_records"] >= 2
    with m.db() as db:
        repeated = audit_integrity.bootstrap_existing(db)
        assert repeated["status"] == "verified"
