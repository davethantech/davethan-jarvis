"""Shared policy and validation primitives for governed business integrations.

This module deliberately contains no network client and never reads credentials.
Concrete CRM and Google adapters must use these guards before making requests.
"""
from __future__ import annotations

import hashlib
import json
import os
from urllib.parse import urlsplit

from fastapi import HTTPException


CRM_RESOURCES = frozenset({"leads", "clients", "projects", "tasks", "invoices"})
GOOGLE_CAPABILITIES = {
    "gmail.read": "https://www.googleapis.com/auth/gmail.readonly",
    "gmail.draft": "https://www.googleapis.com/auth/gmail.compose",
    "calendar.read": "https://www.googleapis.com/auth/calendar.readonly",
    "calendar.write": "https://www.googleapis.com/auth/calendar.events",
}
# CRM data is private by default. Invoice values and employee/HR data are not
# part of the initial assistant API contract.
CRM_READ_FIELDS = {
    "leads": ("id", "company_name", "client_name", "client_email", "status_id",
              "source_id", "next_follow_up", "value", "currency_id", "updated_at"),
    "clients": ("id", "name", "email", "company_name", "status", "created_at", "updated_at"),
    "projects": ("id", "project_name", "status", "start_date", "deadline", "client_id", "updated_at"),
    "tasks": ("id", "heading", "status", "due_date", "project_id", "assigned_to", "updated_at"),
    "invoices": ("id", "invoice_number", "status", "issue_date", "due_date", "total", "currency_id"),
}
ROLE_CAPABILITIES = {
    "admin": frozenset({"crm.read", "crm.write.request", "gmail.read", "gmail.draft",
                        "calendar.read", "calendar.write.request", "integration.manage"}),
    "leadership": frozenset({"crm.read", "crm.write.request", "gmail.read", "gmail.draft",
                             "calendar.read", "calendar.write.request"}),
    "employee": frozenset({"crm.read", "gmail.read", "calendar.read"}),
}


def crm_base_url() -> str:
    value = os.getenv("JARVIS_CRM_URL", "").strip().rstrip("/")
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment or parsed.path not in ("", "/")):
        raise HTTPException(503, "JARVIS_CRM_URL must be an HTTPS origin without credentials or path")
    return value


def require_capability(role: str, capability: str) -> None:
    if capability not in ROLE_CAPABILITIES.get(role, frozenset()):
        raise HTTPException(403, "Integration capability denied")


def crm_resource(resource: str) -> str:
    if resource not in CRM_RESOURCES:
        raise HTTPException(400, "CRM resource is not allowlisted")
    return resource


def crm_fields(resource: str) -> tuple[str, ...]:
    crm_resource(resource)
    return CRM_READ_FIELDS[resource]


def google_scopes(capabilities: list[str]) -> list[str]:
    unknown = set(capabilities) - set(GOOGLE_CAPABILITIES)
    if unknown:
        raise HTTPException(400, "Unknown Google capability")
    # Stable ordering makes consent requests and tests deterministic.
    return [GOOGLE_CAPABILITIES[name] for name in GOOGLE_CAPABILITIES if name in capabilities]


def request_fingerprint(operation: str, payload: dict) -> str:
    """Stable digest for approval binding and duplicate-request detection."""
    if not isinstance(operation, str) or not operation or not isinstance(payload, dict):
        raise ValueError("operation and object payload are required")
    canonical = json.dumps({"operation": operation, "payload": payload},
                           sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
