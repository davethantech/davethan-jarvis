import json

import httpx
import pytest

import workflow_collectors


@pytest.mark.parametrize(('source', 'workflow'), [('github', 'wf05'), ('mail', 'wf07')])
def test_collectors_normalize_minimal_events(monkeypatch, source, workflow):
    for key, value in {
        'JARVIS_COLLECTORS_ENABLED': '1', 'JARVIS_COLLECTOR_N8N_URL': 'https://n8n.test.invalid',
        'JARVIS_COLLECTOR_N8N_HOST': 'n8n.test.invalid', 'JARVIS_COLLECTOR_N8N_TOKEN': 'synthetic-fixture-token-only',
        'JARVIS_COLLECTOR_MAILBOX_ID': 'fixture-inbox',
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(workflow_collectors, 'activity', lambda: {'repository': 'fixture/repo',
                        'commits': 4, 'pull_requests': 2, 'commits_truncated': False,
                        'pull_requests_incomplete': False})
    monkeypatch.setattr(workflow_collectors, 'mail_preview', lambda: [
        {'uid': '123', 'subject': 'Test enquiry', 'date': 'fixture date', 'from': 'private'},
    ])
    sent = []
    original = httpx.Client

    def handler(request):
        assert request.url.path == '/webhook/jarvis-' + workflow
        assert request.url.host == 'n8n.test.invalid'
        assert 'private' not in request.content.decode()
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={})

    monkeypatch.setattr(workflow_collectors.httpx, 'Client',
                        lambda **opts: original(transport=httpx.MockTransport(handler), **opts))
    assert workflow_collectors.collect(source) == 1
    assert workflow_collectors.collect(source) == 1
    assert sent[0] == sent[1]
