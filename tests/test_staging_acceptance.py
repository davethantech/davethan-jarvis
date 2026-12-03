import httpx
import pytest

import staging_acceptance


def test_rejects_insecure_or_unapproved_origins():
    for url in ('http://stage.test.invalid', 'https://other.test.invalid',
                'https://stage.test.invalid:9443', 'https://user@stage.test.invalid'):
        with pytest.raises(ValueError):
            staging_acceptance.origin(url, 'stage.test.invalid')


def test_runner_exercises_configured_paths_without_following_redirects(monkeypatch):
    original = httpx.Client
    responses = {
        '/api/health': {'status': 'ok'}, '/healthz/readiness': {},
        '/api/login': {'csrf': 'fixture'}, '/api/me': {'role': 'admin'},
        '/api/github/activity': {}, '/webhook/jarvis-wf03': {'status': 'already_processed'},
        '/api/agent-profiles/1/jobs': {'id': 2}, '/api/agent-jobs/2': {'status': 'completed'},
        '/api/audit/integrity': {'status': 'verified'},
        '/api/operations/queue-health': {'services': {name: {'status': 'ok'}
            for name in ('archive', 'backup', 'recovery')}},
    }
    requested = []

    def mock(request):
        requested.append(request)
        return httpx.Response(200, json=responses[request.url.path])

    def client(**kwargs):
        assert kwargs['follow_redirects'] is False and kwargs['trust_env'] is False
        return original(transport=httpx.MockTransport(mock), **kwargs)

    monkeypatch.setattr(staging_acceptance.httpx, 'Client', client)
    monkeypatch.setenv('JARVIS_ACCEPTANCE_AGENT_PROFILE', '1')
    staging_acceptance.run('https://stage.test.invalid', 'https://n8n.test.invalid', True, True, ('github',))
    events = [request for request in requested if request.url.path.startswith('/webhook/')]
    assert len(events) == 2
    assert events[0].content == events[1].content


def test_personal_mode_streams_and_removes_only_its_synthetic_thread(monkeypatch):
    original = httpx.Client
    called = []

    def mock(request):
        route = request.url.path
        called.append((request.method, route))
        if route.endswith('/stream'):
            return httpx.Response(200, content=b'{"type":"text"}\n{"type":"done"}\n')
        results = {
            '/api/health': {'status': 'ok'}, '/healthz/readiness': {}, '/api/login': {'csrf': 'fixture'},
            '/api/me': {'role': 'admin'}, '/manifest.webmanifest': {'display': 'standalone'},
            '/api/assistant/preferences': {'mode': 'focused'}, '/api/conversations': {'id': 7},
            '/api/conversations/7': {},
            '/api/assistant/hosted-voice': {'enabled': True, 'enterprise': True},
            '/api/assistant/inbox': {'desktop_requests': 0, 'pending_approvals': None},
        }
        return httpx.Response(200, json=results[route])

    monkeypatch.setattr(staging_acceptance.httpx, 'Client', lambda **kwargs:
                        original(transport=httpx.MockTransport(mock), **kwargs))
    staging_acceptance.run('https://stage.test.invalid', 'https://n8n.test.invalid', True, enterprise_voice=True)
    assert called[-1] == ('DELETE', '/api/conversations/7')
    assert not any(route.startswith('/webhook/') for _, route in called)
