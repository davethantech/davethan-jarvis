from fastapi.testclient import TestClient
from fastapi import HTTPException
import pytest

import n8n_lifecycle
from test_app import clients, m


def valid_workflow(name="JARVIS test workflow"):
    return {
        "name": name,
        "nodes": [{
            "name": "Manual Trigger",
            "type": "n8n-nodes-base.manualTrigger",
            "typeVersion": 1,
            "position": [240, 300],
            "parameters": {},
        }],
        "connections": {},
        "settings": {},
    }


def test_workflow_definition_rejects_code_execution_and_bad_connections():
    unsafe = valid_workflow()
    unsafe["nodes"][0]["type"] = "n8n-nodes-base.executeCommand"
    with pytest.raises(HTTPException) as error:
        n8n_lifecycle.validate_workflow(unsafe)
    assert error.value.status_code == 400

    broken = valid_workflow()
    broken["connections"] = {"Manual Trigger": {"main": [[{
        "node": "Missing Node", "type": "main", "index": 0,
    }]]}}
    with pytest.raises(HTTPException):
        n8n_lifecycle.validate_workflow(broken)


def test_workflow_create_requires_independent_approval_and_executes_once(
    clients, monkeypatch
):
    admin, employee = clients
    m.bootstrap("n8n-reviewer@test.invalid", "fixture-password-1234", "leadership")
    reviewer = TestClient(m.app)
    login = reviewer.post("/api/login", json={
        "email": "n8n-reviewer@test.invalid", "password": "fixture-password-1234",
    })
    reviewer.headers["X-CSRF-Token"] = login.json()["csrf"]

    body = {
        "operation": "create",
        "workflow": valid_workflow(),
    }
    assert employee.post("/api/approval-actions/n8n-workflow", json=body).status_code == 403
    request = admin.post("/api/approval-actions/n8n-workflow", json=body)
    assert request.status_code == 200
    approval_id = request.json()["approval_id"]

    calls = []
    def fake_request(method, path, **kwargs):
        calls.append((method, path, kwargs))
        return {"id": "workflow_123", "name": "JARVIS test workflow",
                "active": False, "versionId": "draft-v1"}
    monkeypatch.setattr(n8n_lifecycle, "_request", fake_request)

    path = f"/api/approvals/{approval_id}"
    assert admin.post(path + "/execute").status_code == 403
    assert calls == []  # requester cannot execute before independent approval
    pending = reviewer.get("/api/approvals").json()
    approval = next(item for item in pending if item["id"] == approval_id)
    decision = {"decision": "approved", "payload_hash": approval["payload_hash"]}
    assert reviewer.post(path + "/decision", json=decision).status_code == 200

    first = admin.post(path + "/execute")
    assert first.status_code == 200
    assert first.json()["result"]["workflow_id"] == "workflow_123"
    assert first.json()["repeated"] is False
    second = admin.post(path + "/execute")
    assert second.status_code == 200
    assert second.json()["repeated"] is True
    assert len(calls) == 1
    assert calls[0][0:2] == ("POST", "/workflows")
    assert calls[0][2]["idempotency_key"]


def test_workflow_change_payload_rejects_path_injection():
    with pytest.raises(Exception):
        n8n_lifecycle.WorkflowChange(
            operation="publish", workflow_id="../other-workflow",
        )


def test_webhook_execution_requires_one_post_webhook():
    flow = valid_workflow()
    flow["nodes"] = [{
        "name": "Webhook",
        "type": "n8n-nodes-base.webhook",
        "typeVersion": 2,
        "position": [240, 300],
        "parameters": {"httpMethod": "POST", "path": "jarvis/intake"},
    }]
    assert n8n_lifecycle._webhook_path(flow) == "jarvis/intake"
    flow["nodes"][0]["parameters"]["path"] = "../admin"
    with pytest.raises(HTTPException):
        n8n_lifecycle._webhook_path(flow)
