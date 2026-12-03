"""Governed n8n workflow lifecycle over the public API.

External writes are never initiated by the model. The model can only submit a
validated request for independent human approval; approved_actions executes it.
"""
import hashlib
import json
import os
import re
from urllib.parse import urlsplit
from typing import Literal

import httpx
from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from credentials import secret

ACTION = "n8n.workflow.change"
MAX_WORKFLOW_BYTES = 100_000
MAX_NODES = 50
BLOCKED_NODE_TYPES = {
    "n8n-nodes-base.code", "n8n-nodes-base.function",
    "n8n-nodes-base.functionItem", "n8n-nodes-base.executeCommand",
    "n8n-nodes-base.ssh", "n8n-nodes-base.readWriteFile",
    "n8n-nodes-base.localFileTrigger", "n8n-nodes-base.ftp",
    "n8n-nodes-base.sftp",
}


class WorkflowChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: Literal['create', 'update', 'publish', 'unpublish', 'trigger']
    workflow_id: str | None = Field(default=None, min_length=1, max_length=128, pattern="^[A-Za-z0-9_-]+$")
    workflow: dict | None = None
    payload: dict | None = None

    @model_validator(mode="after")
    def validate_operation(self):
        if self.operation not in {"create", "update", "publish", "unpublish", "trigger"}:
            raise ValueError("Unsupported n8n operation")
        if self.operation in {"update", "publish", "unpublish", "trigger"} and not self.workflow_id:
            raise ValueError("workflow_id is required")
        if self.operation in {"create", "update"} and self.workflow is None:
            raise ValueError("workflow definition is required")
        if self.operation not in {"create", "update"} and self.workflow is not None:
            raise ValueError("workflow definition is not accepted for this operation")
        if self.operation == "trigger" and self.payload is None:
            raise ValueError("trigger payload is required")
        if self.operation != "trigger" and self.payload is not None:
            raise ValueError("payload is only accepted for trigger")
        return self


def _configuration():
    if os.getenv("JARVIS_N8N_ENABLED") != "1":
        raise HTTPException(503, "n8n integration is not enabled")
    base = secret("JARVIS_N8N_URL").strip().rstrip("/")
    key = secret("N8N_API_KEY").strip()
    parsed = urlsplit(base)
    loopback = parsed.hostname in {"127.0.0.1", "localhost", "::1"}
    if (not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path.rstrip('/').endswith('/api/v1') or '..' in parsed.path.split('/')
            or parsed.scheme not in {"https", "http"}
            or (parsed.scheme == "http" and not loopback)):
        raise HTTPException(503, "JARVIS_N8N_URL must be HTTPS (HTTP is allowed only for loopback)")
    if not key:
        raise HTTPException(503, "n8n API key is missing")
    return base, key


def _request(method, path, *, body=None, params=None, idempotency_key=None):
    base, key = _configuration()
    headers = {"X-N8N-API-KEY": key, "Accept": "application/json"}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    try:
        with httpx.Client(timeout=httpx.Timeout(20, connect=5), follow_redirects=False,
                          trust_env=False) as client:
            response = client.request(method, base + "/api/v1" + path, headers=headers,
                                      json=body, params=params)
            response.raise_for_status()
            if response.status_code == 204 or not response.content:
                return {}
            value = response.json()
            if not isinstance(value, dict):
                raise ValueError("Unexpected n8n response")
            return value
    except httpx.HTTPStatusError as error:
        status = error.response.status_code
        if status in {400, 401, 403, 404, 409, 422, 429}:
            raise HTTPException(status, "n8n rejected the requested operation")
        raise HTTPException(502, "n8n API operation failed")
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "n8n API unavailable or returned an invalid response")


def validate_workflow(value):
    if not isinstance(value, dict):
        raise HTTPException(400, "Workflow must be a JSON object")
    allowed = {"name", "nodes", "connections", "settings", "tags", "staticData", "pinData"}
    if set(value) - allowed:
        raise HTTPException(400, "Workflow contains unsupported top-level fields")
    name, nodes, connections = value.get("name"), value.get("nodes"), value.get("connections")
    if not isinstance(name, str) or not name.strip() or len(name) > 150:
        raise HTTPException(400, "Workflow name must contain 1–150 characters")
    if not isinstance(nodes, list) or not 1 <= len(nodes) <= MAX_NODES:
        raise HTTPException(400, f"Workflow must contain between 1 and {MAX_NODES} nodes")
    if not isinstance(connections, dict) or not isinstance(value.get("settings", {}), dict):
        raise HTTPException(400, "Workflow connections and settings must be objects")
    names = set()
    for node in nodes:
        if not isinstance(node, dict):
            raise HTTPException(400, "Invalid workflow node")
        node_name, node_type = node.get("name"), node.get("type")
        if not isinstance(node_name, str) or not node_name.strip() or node_name in names:
            raise HTTPException(400, "Workflow node names must be unique and non-empty")
        if not isinstance(node_type, str) or len(node_type) > 200:
            raise HTTPException(400, "Workflow node type is invalid")
        if node_type in BLOCKED_NODE_TYPES:
            raise HTTPException(400, f"Node type is prohibited by JARVIS policy: {node_type}")
        if not isinstance(node.get("parameters", {}), dict):
            raise HTTPException(400, "Node parameters must be an object")
        position = node.get("position")
        if (not isinstance(position, list) or len(position) != 2
                or any(type(part) not in (int, float) for part in position)):
            raise HTTPException(400, "Each node requires a two-number position")
        if type(node.get("typeVersion")) not in (int, float):
            raise HTTPException(400, "Each node requires a numeric typeVersion")
        names.add(node_name)
    for source, outputs in connections.items():
        if source not in names or not isinstance(outputs, dict):
            raise HTTPException(400, "Workflow connection references an unknown source node")
        for groups in outputs.values():
            if not isinstance(groups, list):
                raise HTTPException(400, "Invalid workflow connection groups")
            for group in groups:
                if not isinstance(group, list):
                    raise HTTPException(400, "Invalid workflow connection group")
                for edge in group:
                    if not isinstance(edge, dict) or edge.get("node") not in names:
                        raise HTTPException(400, "Workflow connection references an unknown target node")
    cleaned = dict(value)
    cleaned.setdefault("settings", {})
    if len(json.dumps(cleaned, separators=(",", ":"), ensure_ascii=False).encode()) > MAX_WORKFLOW_BYTES:
        raise HTTPException(413, "Workflow definition exceeds 100 KB")
    return cleaned


def _webhook_path(workflow):
    nodes = workflow.get("nodes", [])
    candidates = []
    for node in nodes:
        if str(node.get("type", "")).endswith(".webhook"):
            params = node.get("parameters") or {}
            method = str(params.get("httpMethod", "GET")).upper()
            path = params.get("path")
            if method == "POST" and isinstance(path, str):
                candidates.append(path)
    if len(candidates) != 1:
        raise HTTPException(409, "Execution requires exactly one POST Webhook trigger")
    path = candidates[0].strip("/")
    if (not path or len(path) > 180 or ".." in path
            or not re.fullmatch(r"[A-Za-z0-9_/-]+", path)):
        raise HTTPException(400, "Webhook path is invalid")
    return path


def request_for_user(m, user, arguments):
    try:
        change = WorkflowChange.model_validate(arguments)
    except Exception as error:
        raise HTTPException(400, "Invalid n8n workflow request") from error
    payload = change.model_dump(exclude_none=True)
    if change.workflow is not None:
        payload["workflow"] = validate_workflow(change.workflow)
    if change.payload is not None and len(json.dumps(change.payload).encode()) > 32_000:
        raise HTTPException(413, "Webhook payload exceeds 32 KB")
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    with m.db() as db:
        row = db.execute("""INSERT INTO approvals(actor,action,payload,payload_hash,status,created)
            VALUES(?,?,?,?, 'pending', ?)""",
            (user["id"], ACTION, raw, m.digest(ACTION + "|" + raw), m.now()))
        approval_id = row.lastrowid
        m.audit(db, user["id"], "approval.requested", {
            "id": approval_id, "action": ACTION, "operation": change.operation,
        })
    return {"approval_id": approval_id, "status": "pending",
            "operation": change.operation, "requires_independent_approval": True}


def execute_approved(m, db, approval, user):
    raw = approval["payload"]
    try:
        change = WorkflowChange.model_validate_json(raw)
    except Exception as error:
        raise HTTPException(409, "Approved n8n payload is invalid") from error
    key = hashlib.sha256((str(approval["id"]) + "|" + approval["payload_hash"]).encode()).hexdigest()
    operation = change.operation
    if operation == "create":
        body = validate_workflow(change.workflow)
        result = _request("POST", "/workflows", body=body, idempotency_key=key)
    elif operation == "update":
        body = validate_workflow(change.workflow)
        result = _request("PUT", "/workflows/" + change.workflow_id,
                          body=body, params={"publishIfActive": "false"})
    elif operation in {"publish", "unpublish"}:
        suffix = "publish" if operation == "publish" else "unpublish"
        try:
            result = _request("POST", f"/workflows/{change.workflow_id}/{suffix}",
                              body={}, idempotency_key=key)
        except HTTPException as error:
            if error.status_code != 404:
                raise
            legacy = "activate" if operation == "publish" else "deactivate"
            result = _request("POST", f"/workflows/{change.workflow_id}/{legacy}",
                              body={}, idempotency_key=key)
    else:
        workflow = _request("GET", "/workflows/" + change.workflow_id)
        if workflow.get("active") is not True:
            raise HTTPException(409, "Only a published workflow can be triggered")
        path = _webhook_path(workflow)
        webhook_base = os.getenv("JARVIS_N8N_WEBHOOK_BASE_URL", "").strip().rstrip("/")
        if not webhook_base:
            parsed = urlsplit(_configuration()[0])
            webhook_base = f"{parsed.scheme}://{parsed.netloc}"
        api_parsed, hook_parsed = urlsplit(_configuration()[0]), urlsplit(webhook_base)
        if (hook_parsed.scheme != api_parsed.scheme or hook_parsed.hostname != api_parsed.hostname
                or hook_parsed.port != api_parsed.port or hook_parsed.username or hook_parsed.password):
            raise HTTPException(503, "Webhook base must use the configured n8n host")
        try:
            with httpx.Client(timeout=httpx.Timeout(20, connect=5), follow_redirects=False,
                              trust_env=False) as client:
                response = client.post(webhook_base + "/webhook/" + path,
                    headers={"X-Jarvis-Approval": str(approval["id"])},
                    json=change.payload)
                response.raise_for_status()
                result = {"triggered": True, "http_status": response.status_code,
                          "response_excerpt": response.text[:1000]}
        except httpx.HTTPStatusError as error:
            raise HTTPException(502, f"n8n webhook returned HTTP {error.response.status_code}")
        except httpx.HTTPError:
            raise HTTPException(502, "n8n webhook request failed; execution outcome may be unknown")
    safe = {
        "operation": operation,
        "workflow_id": str(result.get("id", change.workflow_id or "")),
        "name": result.get("name"),
        "active": result.get("active"),
        "versionId": result.get("versionId"),
        "triggered": result.get("triggered"),
        "http_status": result.get("http_status"),
        "response_excerpt": result.get("response_excerpt"),
    }
    db.execute("INSERT INTO approval_results(approval_id,result,created) VALUES(?,?,?)",
               (approval["id"], json.dumps(safe, sort_keys=True), m.now()))
    m.audit(db, user["id"], "n8n.workflow." + operation, {
        "approval_id": approval["id"], "workflow_id": safe["workflow_id"],
        "version_id": safe["versionId"], "requester": approval["actor"],
        "reviewer": approval["reviewer"],
    })
    return safe


def install(m):
    @m.app.post("/api/approval-actions/n8n-workflow")
    def request_change(body: WorkflowChange, user=Depends(m.perm("manage"))):
        return request_for_user(m, user, body.model_dump(exclude_none=True))

    @m.app.get("/api/n8n/workflows/{workflow_id}/history")
    def workflow_history(workflow_id: str, user=Depends(m.perm("manage"))):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", workflow_id):
            raise HTTPException(400, "Invalid workflow ID")
        return _request("GET", "/workflows/" + workflow_id + "/history",
                        params={"limit": 50})

    @m.app.get("/api/n8n/workflows/{workflow_id}/versions/{version_id}")
    def workflow_version(workflow_id: str, version_id: str, user=Depends(m.perm("manage"))):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", workflow_id) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", version_id):
            raise HTTPException(400, "Invalid workflow or version ID")
        return _request("GET", "/workflows/" + workflow_id + "/versions/" + version_id)

    @m.app.get("/api/n8n/workflows/{workflow_id}/executions")
    def workflow_executions(workflow_id: str, user=Depends(m.perm("manage"))):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", workflow_id):
            raise HTTPException(400, "Invalid workflow ID")
        return _request("GET", "/executions",
                        params={"workflowId": workflow_id, "limit": 50, "includeData": "false"})

    @m.app.get("/api/n8n/executions/{execution_id}")
    def execution_detail(execution_id: str, user=Depends(m.perm("manage"))):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", execution_id):
            raise HTTPException(400, "Invalid execution ID")
        return _request("GET", "/executions/" + execution_id,
                        params={"includeData": "false", "redactExecutionData": "true"})
)
    workflow: dict | None = None
    payload: dict | None = None

    @model_validator(mode="after")
    def validate_operation(self):
        if self.operation not in {"create", "update", "publish", "unpublish", "trigger"}:
            raise ValueError("Unsupported n8n operation")
        if self.operation in {"update", "publish", "unpublish", "trigger"} and not self.workflow_id:
            raise ValueError("workflow_id is required")
        if self.operation in {"create", "update"} and self.workflow is None:
            raise ValueError("workflow definition is required")
        if self.operation not in {"create", "update"} and self.workflow is not None:
            raise ValueError("workflow definition is not accepted for this operation")
        if self.operation == "trigger" and self.payload is None:
            raise ValueError("trigger payload is required")
        if self.operation != "trigger" and self.payload is not None:
            raise ValueError("payload is only accepted for trigger")
        return self


def _configuration():
    if os.getenv("JARVIS_N8N_ENABLED") != "1":
        raise HTTPException(503, "n8n integration is not enabled")
    base = secret("JARVIS_N8N_URL").strip().rstrip("/")
    key = secret("N8N_API_KEY").strip()
    parsed = urlsplit(base)
    loopback = parsed.hostname in {"127.0.0.1", "localhost", "::1"}
    if (not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.scheme not in {"https", "http"}
            or (parsed.scheme == "http" and not loopback)):
        raise HTTPException(503, "JARVIS_N8N_URL must be HTTPS (HTTP is allowed only for loopback)")
    if not key:
        raise HTTPException(503, "n8n API key is missing")
    return base, key


def _request(method, path, *, body=None, params=None, idempotency_key=None):
    base, key = _configuration()
    headers = {"X-N8N-API-KEY": key, "Accept": "application/json"}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    try:
        with httpx.Client(timeout=httpx.Timeout(20, connect=5), follow_redirects=False,
                          trust_env=False) as client:
            response = client.request(method, base + "/api/v1" + path, headers=headers,
                                      json=body, params=params)
            response.raise_for_status()
            if response.status_code == 204 or not response.content:
                return {}
            value = response.json()
            if not isinstance(value, dict):
                raise ValueError("Unexpected n8n response")
            return value
    except httpx.HTTPStatusError as error:
        status = error.response.status_code
        if status in {400, 401, 403, 404, 409, 422, 429}:
            raise HTTPException(status, "n8n rejected the requested operation")
        raise HTTPException(502, "n8n API operation failed")
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "n8n API unavailable or returned an invalid response")


def validate_workflow(value):
    if not isinstance(value, dict):
        raise HTTPException(400, "Workflow must be a JSON object")
    allowed = {"name", "nodes", "connections", "settings", "tags", "staticData", "pinData"}
    if set(value) - allowed:
        raise HTTPException(400, "Workflow contains unsupported top-level fields")
    name, nodes, connections = value.get("name"), value.get("nodes"), value.get("connections")
    if not isinstance(name, str) or not name.strip() or len(name) > 150:
        raise HTTPException(400, "Workflow name must contain 1–150 characters")
    if not isinstance(nodes, list) or not 1 <= len(nodes) <= MAX_NODES:
        raise HTTPException(400, f"Workflow must contain between 1 and {MAX_NODES} nodes")
    if not isinstance(connections, dict) or not isinstance(value.get("settings", {}), dict):
        raise HTTPException(400, "Workflow connections and settings must be objects")
    names = set()
    for node in nodes:
        if not isinstance(node, dict):
            raise HTTPException(400, "Invalid workflow node")
        node_name, node_type = node.get("name"), node.get("type")
        if not isinstance(node_name, str) or not node_name.strip() or node_name in names:
            raise HTTPException(400, "Workflow node names must be unique and non-empty")
        if not isinstance(node_type, str) or len(node_type) > 200:
            raise HTTPException(400, "Workflow node type is invalid")
        if node_type in BLOCKED_NODE_TYPES:
            raise HTTPException(400, f"Node type is prohibited by JARVIS policy: {node_type}")
        if not isinstance(node.get("parameters", {}), dict):
            raise HTTPException(400, "Node parameters must be an object")
        names.add(node_name)
    for source, outputs in connections.items():
        if source not in names or not isinstance(outputs, dict):
            raise HTTPException(400, "Workflow connection references an unknown source node")
        for groups in outputs.values():
            if not isinstance(groups, list):
                raise HTTPException(400, "Invalid workflow connection groups")
            for group in groups:
                if not isinstance(group, list):
                    raise HTTPException(400, "Invalid workflow connection group")
                for edge in group:
                    if not isinstance(edge, dict) or edge.get("node") not in names:
                        raise HTTPException(400, "Workflow connection references an unknown target node")
    cleaned = dict(value)
    cleaned.setdefault("settings", {})
    if len(json.dumps(cleaned, separators=(",", ":"), ensure_ascii=False).encode()) > MAX_WORKFLOW_BYTES:
        raise HTTPException(413, "Workflow definition exceeds 100 KB")
    return cleaned


def _webhook_path(workflow):
    nodes = workflow.get("nodes", [])
    candidates = []
    for node in nodes:
        if str(node.get("type", "")).endswith(".webhook"):
            params = node.get("parameters") or {}
            method = str(params.get("httpMethod", "GET")).upper()
            path = params.get("path")
            if method == "POST" and isinstance(path, str):
                candidates.append(path)
    if len(candidates) != 1:
        raise HTTPException(409, "Execution requires exactly one POST Webhook trigger")
    path = candidates[0].strip("/")
    if (not path or len(path) > 180 or ".." in path
            or not re.fullmatch(r"[A-Za-z0-9_/-]+", path)):
        raise HTTPException(400, "Webhook path is invalid")
    return path


def request_for_user(m, user, arguments):
    try:
        change = WorkflowChange.model_validate(arguments)
    except Exception as error:
        raise HTTPException(400, "Invalid n8n workflow request") from error
    payload = change.model_dump(exclude_none=True)
    if change.workflow is not None:
        payload["workflow"] = validate_workflow(change.workflow)
    if change.payload is not None and len(json.dumps(change.payload).encode()) > 32_000:
        raise HTTPException(413, "Webhook payload exceeds 32 KB")
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    with m.db() as db:
        row = db.execute("""INSERT INTO approvals(actor,action,payload,payload_hash,status,created)
            VALUES(?,?,?,?, 'pending', ?)""",
            (user["id"], ACTION, raw, m.digest(ACTION + "|" + raw), m.now()))
        approval_id = row.lastrowid
        m.audit(db, user["id"], "approval.requested", {
            "id": approval_id, "action": ACTION, "operation": change.operation,
        })
    return {"approval_id": approval_id, "status": "pending",
            "operation": change.operation, "requires_independent_approval": True}


def execute_approved(m, db, approval, user):
    raw = approval["payload"]
    try:
        change = WorkflowChange.model_validate_json(raw)
    except Exception as error:
        raise HTTPException(409, "Approved n8n payload is invalid") from error
    key = hashlib.sha256((str(approval["id"]) + "|" + approval["payload_hash"]).encode()).hexdigest()
    operation = change.operation
    if operation == "create":
        body = validate_workflow(change.workflow)
        result = _request("POST", "/workflows", body=body, idempotency_key=key)
    elif operation == "update":
        body = validate_workflow(change.workflow)
        result = _request("PUT", "/workflows/" + change.workflow_id,
                          body=body, params={"publishIfActive": "false"})
    elif operation in {"publish", "unpublish"}:
        suffix = "publish" if operation == "publish" else "unpublish"
        try:
            result = _request("POST", f"/workflows/{change.workflow_id}/{suffix}",
                              body={}, idempotency_key=key)
        except HTTPException as error:
            if error.status_code != 404:
                raise
            legacy = "activate" if operation == "publish" else "deactivate"
            result = _request("POST", f"/workflows/{change.workflow_id}/{legacy}",
                              body={}, idempotency_key=key)
    else:
        workflow = _request("GET", "/workflows/" + change.workflow_id)
        path = _webhook_path(workflow)
        webhook_base = os.getenv("JARVIS_N8N_WEBHOOK_BASE_URL", "").strip().rstrip("/")
        if not webhook_base:
            parsed = urlsplit(_configuration()[0])
            webhook_base = f"{parsed.scheme}://{parsed.netloc}"
        api_parsed, hook_parsed = urlsplit(_configuration()[0]), urlsplit(webhook_base)
        if (hook_parsed.scheme != api_parsed.scheme or hook_parsed.hostname != api_parsed.hostname
                or hook_parsed.port != api_parsed.port or hook_parsed.username or hook_parsed.password):
            raise HTTPException(503, "Webhook base must use the configured n8n host")
        _, api_key = _configuration()
        try:
            with httpx.Client(timeout=httpx.Timeout(20, connect=5), follow_redirects=False,
                              trust_env=False) as client:
                response = client.post(webhook_base + "/webhook/" + path,
                    headers={"X-Jarvis-Approval": str(approval["id"])},
                    json=change.payload)
                response.raise_for_status()
                result = {"triggered": True, "http_status": response.status_code,
                          "response_excerpt": response.text[:1000]}
        except httpx.HTTPStatusError as error:
            raise HTTPException(502, f"n8n webhook returned HTTP {error.response.status_code}")
        except httpx.HTTPError:
            raise HTTPException(502, "n8n webhook request failed; execution outcome may be unknown")
    safe = {
        "operation": operation,
        "workflow_id": str(result.get("id", change.workflow_id or "")),
        "name": result.get("name"),
        "active": result.get("active"),
        "versionId": result.get("versionId"),
        "triggered": result.get("triggered"),
        "http_status": result.get("http_status"),
        "response_excerpt": result.get("response_excerpt"),
    }
    db.execute("INSERT INTO approval_results(approval_id,result,created) VALUES(?,?,?)",
               (approval["id"], json.dumps(safe, sort_keys=True), m.now()))
    m.audit(db, user["id"], "n8n.workflow." + operation, {
        "approval_id": approval["id"], "workflow_id": safe["workflow_id"],
        "version_id": safe["versionId"], "requester": approval["actor"],
        "reviewer": approval["reviewer"],
    })
    return safe


def install(m):
    @m.app.post("/api/approval-actions/n8n-workflow")
    def request_change(body: WorkflowChange, user=Depends(m.perm("manage"))):
        return request_for_user(m, user, body.model_dump(exclude_none=True))

    @m.app.get("/api/n8n/workflows/{workflow_id}/history")
    def workflow_history(workflow_id: str, user=Depends(m.perm("manage"))):
        return _request("GET", "/workflows/" + workflow_id + "/history",
                        params={"limit": 50})

    @m.app.get("/api/n8n/workflows/{workflow_id}/executions")
    def workflow_executions(workflow_id: str, user=Depends(m.perm("manage"))):
        return _request("GET", "/executions",
                        params={"workflowId": workflow_id, "limit": 50, "includeData": "false"})

    @m.app.get("/api/n8n/executions/{execution_id}")
    def execution_detail(execution_id: str, user=Depends(m.perm("manage"))):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", execution_id):
            raise HTTPException(400, "Invalid execution ID")
        return _request("GET", "/executions/" + execution_id,
                        params={"includeData": "false", "redactExecutionData": "true"})
