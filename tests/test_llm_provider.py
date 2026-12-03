import os

import pytest

import llm_provider


def test_extract_text_from_responses_payload():
    payload = {
        "status": "completed",
        "output": [{
            "type": "message",
            "role": "assistant",
            "content": [{"type": "output_text", "text": "Hello from JARVIS."}],
        }],
    }
    assert llm_provider._extract_text(payload) == "Hello from JARVIS."


def test_extract_text_rejects_incomplete_response():
    with pytest.raises(llm_provider.ProviderFailure):
        llm_provider._extract_text({"status": "incomplete", "output": []})


def test_extract_text_rejects_refusal():
    payload = {
        "status": "completed",
        "output": [{
            "type": "message",
            "role": "assistant",
            "content": [{"type": "refusal", "refusal": "I cannot help with that."}],
        }],
    }
    with pytest.raises(llm_provider.ProviderFailure):
        llm_provider._extract_text(payload)


def test_generate_uses_bounded_local_history_and_no_provider_storage(monkeypatch):
    monkeypatch.setenv("JARVIS_AI_ENABLED", "1")
    monkeypatch.setenv("OPENAI_MODEL", "test-model")
    monkeypatch.setattr(llm_provider, "secret", lambda name: "test-key")

    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "status": "completed",
                "output": [{
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": "Test answer."}],
                }],
            }

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return FakeResponse()

    monkeypatch.setattr(llm_provider.httpx, "post", fake_post)
    answer = llm_provider.generate(
        "Current question",
        [{"prompt": "Earlier question", "answer": "Earlier answer"}],
        [{"id": 7, "title": "Internal", "excerpt": "Staff only", "visibility": "staff"},
         {"id": 8, "title": "Restricted", "excerpt": "Do not send", "visibility": "admin"}],
    )

    assert answer == "Test answer."
    assert captured["url"] == "https://api.openai.com/v1/responses"
    payload = captured["json"]
    assert payload["store"] is False
    assert payload["input"][0]["content"] == "Earlier question"
    assert payload["input"][1]["content"] == "Earlier answer"
    assert "Staff only" not in payload["input"][-1]["content"]  # sources require explicit opt-in


def test_generate_requires_explicit_ai_enablement(monkeypatch):
    monkeypatch.setenv("JARVIS_AI_ENABLED", "0")
    with pytest.raises(llm_provider.ProviderNotConfigured):
        llm_provider.generate("hello", [])
