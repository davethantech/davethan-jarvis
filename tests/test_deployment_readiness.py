import sys
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import deployment_readiness
from test_app import m


def test_readiness_is_blocked_by_default():
    result = deployment_readiness.assess(m, verify_n8n=False)
    assert result["status"] == "blocked"
    assert result["production_actions"] is False
    assert result["unrestricted_actions_supported"] is False
    assert "deployment_mode" in result["blockers"]
    assert "postgresql" in result["blockers"]


def test_readiness_requires_verified_production_configuration(monkeypatch):
    settings = {
        "JARVIS_DEPLOYMENT_MODE": "production",
        "JARVIS_SECURE_COOKIE": "1",
        "JARVIS_ALLOWED_HOSTS": "jarvis.davethan.tech",
        "JARVIS_REQUIRE_POSTGRES": "1",
        "JARVIS_DATABASE_URL": "postgresql://fixture:fixture@127.0.0.1:5432/jarvis",
        "JARVIS_AUDIT_HMAC_KEY": "a" * 48,
        "JARVIS_GOOGLE_ENABLED": "1",
        "GOOGLE_CLIENT_ID": "client-id",
        "GOOGLE_CLIENT_SECRET": "client-secret",
        "GOOGLE_REDIRECT_URI": "https://jarvis.davethan.tech/api/auth/google/callback",
        "GOOGLE_ALLOWED_DOMAIN": "davethan.tech",
        "JARVIS_SSO_MFA_ENFORCED": "1",
        "JARVIS_LOCAL_LOGIN_ENABLED": "0",
        "JARVIS_AI_ENABLED": "1",
        "OPENAI_API_KEY": "fixture-api-key",
        "OPENAI_MODEL": "fixture-model",
        "JARVIS_TOOL_CALLING_ENABLED": "1",
        "JARVIS_N8N_ENABLED": "1",
        "JARVIS_N8N_INSTANCE_REVIEWED": "1",
        "JARVIS_N8N_NODE_POLICY_REVIEWED": "1",
        "JARVIS_N8N_URL": "http://127.0.0.1:5678",
        "N8N_API_KEY": "fixture-n8n-key",
        "JARVIS_N8N_WRITE_SCOPES_VERIFIED": "1",
        "JARVIS_PRODUCTION_HOST_REVIEWED": "1",
        "JARVIS_PRODUCTION_BACKUP_RESTORE_VERIFIED": "1",
        "JARVIS_PRODUCTION_MONITORING_CONFIGURED": "1",
        "JARVIS_PRODUCTION_ACTION_POLICY_REVIEWED": "1",
    }
    for key, value in settings.items():
        monkeypatch.setenv(key, value)

    class FakeConnection:
        dialect = "postgresql"

        def execute(self, statement):
            class Result:
                @staticmethod
                def fetchone():
                    return (1,)
            return Result()

    @contextmanager
    def fake_db():
        yield FakeConnection()

    monkeypatch.setattr(m, "db", fake_db)
    import integrations
    monkeypatch.setattr(integrations, "n8n_status", lambda: [{"id": "test"}])

    result = deployment_readiness.assess(m, verify_n8n=True)
    assert result["status"] == "ready"
    assert result["production_actions"] is True
    assert result["blockers"] == []


def test_n8n_connectivity_is_a_separate_live_gate(monkeypatch):
    monkeypatch.setenv("JARVIS_DEPLOYMENT_MODE", "production")
    monkeypatch.setenv("JARVIS_N8N_ENABLED", "1")
    monkeypatch.setenv("JARVIS_N8N_URL", "https://n8n.example.test")
    monkeypatch.setenv("N8N_API_KEY", "fixture")
    import integrations
    monkeypatch.setattr(integrations, "n8n_status", lambda: (_ for _ in ()).throw(RuntimeError()))
    result = deployment_readiness.assess(m, verify_n8n=True)
    assert result["n8n_connection"]["ok"] is False
    assert "n8n_connection" in result["blockers"]
