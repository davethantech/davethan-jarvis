import pytest

import llm_provider


def test_extract_openai_text_from_responses_payload():
    payload = {
        "status": "completed",
        "output": [{
            "type": "message", "role": "assistant",
            "content": [{"type": "output_text", "text": "Hello from JARVIS."}],
        }],
    }
    assert llm_provider._extract_openai_text(payload) == "Hello from JARVIS."


def test_extract_openai_text_rejects_incomplete_response():
    with pytest.raises(llm_provider.ProviderFailure):
        llm_provider._extract_openai_text({"status": "incomplete", "output": []})


def test_extract_openai_text_rejects_refusal():
    payload = {
        "status": "completed",
        "output": [{
            "type": "message", "role": "assistant",
            "content": [{"type": "refusal", "refusal": "I cannot help with that."}],
        }],
    }
    with pytest.raises(llm_provider.ProviderFailure):
        llm_provider._extract_openai_text(payload)


def test_default_provider_is_local_ollama_and_sends_context(monkeypatch):
    monkeypatch.setenv("JARVIS_AI_ENABLED", "1")
    monkeypatch.delenv("JARVIS_LLM_PROVIDER", raising=False)
    monkeypatch.setenv("JARVIS_OLLAMA_MODEL", "qwen2.5:1.5b")
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"message": {"content": "Local test answer."}}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return FakeResponse()

    monkeypatch.setattr(llm_provider.httpx, "post", fake_post)
    answer = llm_provider.generate(
        "Current question",
        [{"prompt": "Earlier question", "answer": "Earlier answer"}],
        [{"id": 8, "title": "Authorised", "excerpt": "Private VPS data"}],
    )

    assert answer == "Local test answer."
    assert captured["url"] == "http://127.0.0.1:11434/api/chat"
    messages = captured["json"]["messages"]
    assert messages[1]["content"] == "Earlier question"
    assert messages[2]["content"] == "Earlier answer"
    assert "Private VPS data" in messages[-1]["content"]
    assert captured["json"]["stream"] is False


def test_ollama_rejects_non_loopback_url(monkeypatch):
    monkeypatch.setenv("JARVIS_AI_ENABLED", "1")
    monkeypatch.setenv("JARVIS_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("JARVIS_OLLAMA_URL", "http://example.com:11434")
    with pytest.raises(llm_provider.ProviderNotConfigured):
        llm_provider.generate("hello", [])


def test_openai_provider_requires_credentials(monkeypatch):
    monkeypatch.setenv("JARVIS_AI_ENABLED", "1")
    monkeypatch.setenv("JARVIS_LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_MODEL", "test-model")
    monkeypatch.setattr(llm_provider, "secret", lambda name: "")
    with pytest.raises(llm_provider.ProviderNotConfigured):
        llm_provider.generate("hello", [])


def test_generate_requires_explicit_ai_enablement(monkeypatch):
    monkeypatch.setenv("JARVIS_AI_ENABLED", "0")
    with pytest.raises(llm_provider.ProviderNotConfigured):
        llm_provider.generate("hello", [])
