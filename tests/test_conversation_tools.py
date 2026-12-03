import os
from unittest.mock import Mock

import pytest
from fastapi import HTTPException

import conversation_tools as tools


class FakeDB:
    def __init__(self, rows=None):
        self.rows = rows or []
    def execute(self, sql, params=()):
        result = Mock()
        result.__iter__ = lambda _self: iter(self.rows)
        return result


def test_n8n_requires_explicit_https_configuration(monkeypatch):
    monkeypatch.setenv("JARVIS_N8N_ENABLED", "1")
    monkeypatch.setenv("N8N_API_KEY", "test-key")
    monkeypatch.setenv("JARVIS_N8N_URL", "http://remote-n8n.example.test")
    with pytest.raises(HTTPException) as exc:
        tools.n8n_tool({"active_only": False})
    assert exc.value.status_code == 503
    assert "HTTPS" in exc.value.detail


def test_n8n_requires_boolean_filter(monkeypatch):
    monkeypatch.setenv("JARVIS_N8N_ENABLED", "1")
    monkeypatch.setenv("N8N_API_KEY", "test-key")
    monkeypatch.setenv("JARVIS_N8N_URL", "https://n8n.example.test")
    with pytest.raises(HTTPException) as exc:
        tools.n8n_tool({"active_only": "false"})
    assert exc.value.status_code == 400


def test_github_requires_configured_repository(monkeypatch):
    monkeypatch.setenv("JARVIS_GITHUB_ACTIVITY_ENABLED", "1")
    monkeypatch.setenv("JARVIS_GITHUB_ACTIVITY_REPO", "not a repository")
    with pytest.raises(HTTPException) as exc:
        tools.github_tool("github_recent_activity", {"days": 1})
    assert exc.value.status_code == 503


def test_days_are_bounded():
    with pytest.raises(HTTPException):
        tools._days(30)
    with pytest.raises(HTTPException):
        tools._days(True)


def test_company_summary_enforces_restricted_roles():
    m = Mock()
    m.KINDS = {"sales", "projects"}
    m.RESTRICTED = {"sales"}
    user = {"id": 4, "role": "employee"}
    with pytest.raises(HTTPException) as exc:
        tools.execute(m, user, "company_record_summary", {"module": "sales"})
    assert exc.value.status_code == 403


def test_company_summary_reads_only_the_requested_module():
    class Row(dict):
        pass
    class DB:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def execute(self, query, params):
            assert "FROM records WHERE kind=?" in query
            assert params == ("projects",)
            return [Row(status="active", count=3)]
    m = Mock()
    m.KINDS = {"projects"}
    m.RESTRICTED = {"sales"}
    m.db.return_value = DB()
    result = tools.execute(m, {"role": "employee"}, "company_record_summary", {"module": "projects"})
    assert result["counts"] == {"active": 3}
    assert result["source"] == "JARVIS records database"


def test_unknown_tool_never_executes():
    m = Mock()
    with pytest.raises(HTTPException) as exc:
        tools.execute(m, {"role": "admin"}, "run_shell", {})
    assert exc.value.status_code == 400
