import json
import runpy
from pathlib import Path

import httpx
import pytest

import event_sources

fixtures = runpy.run_path(str(Path(__file__).with_name('provider-events.py')))


@pytest.mark.parametrize('workflow', fixtures['SAMPLES'])
def test_source_pull_allowlists_and_deduplicates(monkeypatch, workflow):
    source, payload = fixtures['fixture'](workflow)
    payload['data']['items'] *= 2
    monkeypatch.setenv(source.token_credential, 'synthetic-fixture-token-only')
    original = httpx.Client

    def mock(request):
        assert request.url.host == source.host
        assert request.headers['Authorization'].startswith('Bearer ')
        return httpx.Response(200, json=payload)

    monkeypatch.setattr(event_sources.httpx, 'Client', lambda **kw:
                        original(transport=httpx.MockTransport(mock), **kw))
    slug, items = event_sources.pull(source)
    assert slug == workflow.lower()
    assert len(items) == 1
    assert 'private' not in json.dumps(items)
    assert event_sources.pull(source)[1] == items
