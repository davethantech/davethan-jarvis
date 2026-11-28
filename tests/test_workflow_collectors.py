import json

import httpx
import pytest

import workflow_collectors


@pytest.mark.parametrize(('source', 'workflow'), [('github', 'wf05'), ('mail', 'wf07'), ('github-ci', 'wf06')])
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
    monkeypatch.setattr(workflow_collectors, 'failed_runs', lambda: ('fixture/repo', [(123, 1)]))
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


def test_website_probe_reports_http_code_without_sending_body(monkeypatch):
    monkeypatch.setenv('JARVIS_COLLECTOR_MONITOR_URL', 'https://fixture.test.invalid/health')
    monkeypatch.setenv('JARVIS_COLLECTOR_MONITOR_HOST', 'fixture.test.invalid')
    original = httpx.Client
    monkeypatch.setattr(workflow_collectors.httpx, 'Client', lambda **opts: original(
        transport=httpx.MockTransport(lambda request: httpx.Response(503, content=b'private')), **opts))
    workflow, observations = workflow_collectors.normalized('website')
    assert workflow == 'wf03'
    assert observations[0]['http_status'] == 503
    assert 'private' not in str(observations)


def test_tls_probe_checks_expected_hostname_and_expiry(monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace

    hostname = 'fixture.test.invalid'
    monkeypatch.setenv('JARVIS_COLLECTOR_MONITOR_URL', 'https://' + hostname)
    monkeypatch.setenv('JARVIS_COLLECTOR_MONITOR_HOST', hostname)
    monkeypatch.setattr(workflow_collectors.socket, 'create_connection', lambda *a, **kw: nullcontext())

    def wrap(connection, *, server_hostname):
        assert server_hostname == hostname
        return nullcontext(SimpleNamespace(getpeercert=lambda: {'notAfter': 'Dec 20 00:00:00 2026 GMT'}))

    monkeypatch.setattr(workflow_collectors.ssl, 'create_default_context', lambda: SimpleNamespace(wrap_socket=wrap))
    monkeypatch.setattr(workflow_collectors.ssl, 'cert_time_to_seconds', lambda value:
                        workflow_collectors.datetime.now(workflow_collectors.timezone.utc).timestamp() + 11 * 86400)
    workflow, observations = workflow_collectors.normalized('tls')
    assert workflow == 'wf04'
    assert observations[0]['days_remaining'] in {10, 11}
