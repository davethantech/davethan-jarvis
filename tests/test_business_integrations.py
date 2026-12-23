import pytest
from fastapi import HTTPException

import business_integrations as bi


def test_crm_origin_requires_https_origin_only(monkeypatch):
    monkeypatch.setenv("JARVIS_CRM_URL", "https://crm.example.com")
    assert bi.crm_base_url() == "https://crm.example.com"
    for value in ("http://crm.example.com", "https://user:pass@crm.example.com",
                  "https://crm.example.com/api", "https://crm.example.com?token=x"):
        monkeypatch.setenv("JARVIS_CRM_URL", value)
        with pytest.raises(HTTPException) as error:
            bi.crm_base_url()
        assert error.value.status_code == 503


def test_crm_resource_and_fields_are_allowlisted():
    assert "client_email" in bi.crm_fields("leads")
    assert "total" in bi.crm_fields("invoices")
    with pytest.raises(HTTPException) as error:
        bi.crm_fields("employees")
    assert error.value.status_code == 400


def test_role_capabilities_are_default_deny():
    bi.require_capability("employee", "crm.read")
    with pytest.raises(HTTPException) as error:
        bi.require_capability("employee", "crm.write.request")
    assert error.value.status_code == 403
    with pytest.raises(HTTPException):
        bi.require_capability("unknown-role", "crm.read")


def test_google_scopes_are_minimal_and_deterministic():
    assert bi.google_scopes(["gmail.read", "calendar.read"]) == [
        "https://www.googleapis.com/auth/gmail.readonly",
        "https://www.googleapis.com/auth/calendar.readonly",
    ]
    assert bi.google_scopes([]) == []
    with pytest.raises(HTTPException) as error:
        bi.google_scopes(["gmail.send"])
    assert error.value.status_code == 400


def test_request_fingerprint_is_stable_and_payload_sensitive():
    first = bi.request_fingerprint("crm.lead.update", {"id": 4, "status": "qualified"})
    assert first == bi.request_fingerprint("crm.lead.update", {"status": "qualified", "id": 4})
    assert first != bi.request_fingerprint("crm.lead.update", {"id": 4, "status": "lost"})
    assert first != bi.request_fingerprint("crm.client.update", {"id": 4, "status": "qualified"})
