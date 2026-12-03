import httpx

import app
import hosted_voice
from test_app import clients


BASE = '/api/assistant/hosted-voice'
OFFER = 'v=0\r\ns=Disposable mock offer'


def test_hosted_voice_grants_budget_and_provider(monkeypatch, clients):
    admin, employee = clients
    monkeypatch.setenv('JARVIS_HOSTED_VOICE_ENABLED', '1')
    monkeypatch.setenv('OPENAI_API_KEY', 'mock-only')
    monkeypatch.setenv('JARVIS_VOICE_DAILY_MICROS', '250000')
    requests = []

    def handler(request):
        requests.append(request)
        assert request.headers['Authorization'] == 'Bearer mock-only'
        if request.url.path.endswith('/hangup'):
            return httpx.Response(204)
        assert request.headers['Content-Type'].startswith('multipart/form-data')
        for marker in (b'server_vad', b'interrupt_response', b'cedar', b'Lead with the decision'):
            assert marker in request.content
        return httpx.Response(201, headers={'Location': '/v1/realtime/calls/rtc_fixture'},
                              text='v=0\r\ns=Disposable mock answer')

    with httpx.Client(transport=httpx.MockTransport(handler)) as provider:
        monkeypatch.setattr(hosted_voice.httpx, 'post', provider.post)
        assert admin.get(BASE).json() == {'enabled': True}
        assert admin.post(BASE + '/grant', json={'consent': False}).status_code == 422
        assert admin.post(BASE + '/grant', headers={'X-CSRF-Token': 'invalid'},
                          json={'consent': True}).status_code == 403
        response = admin.post(BASE + '/grant', json={'consent': True, 'voice': 'cedar',
                                                    'personality': 'executive'})
        assert response.status_code == 200
        assert 'no-store' in response.headers['Cache-Control']
        grant = response.json()['grant']
        body = {'grant': grant, 'sdp': OFFER}
        assert admin.post(BASE + '/grant', json={'consent': True}).status_code == 429
        assert employee.post(BASE + '/offer', json=body).status_code == 409
        assert admin.post(BASE + '/offer', json=body).json()['sdp'].endswith('mock answer')
        assert admin.post(BASE + '/offer', json=body).status_code == 409
        assert employee.post(BASE + '/close', json={'grant': grant}).status_code == 204
        assert len(requests) == 1
        with app.db() as db:
            db.execute('UPDATE voice_leases SET expires=0')
        hosted_voice.sweep(app)
        assert len(requests) == 2 and requests[-1].url.path.endswith('/rtc_fixture/hangup')
        next_grant = employee.post(BASE + '/grant', json={'consent': True}).json()['grant']
        assert employee.post(BASE + '/offer', json={'grant': next_grant, 'sdp': OFFER}).status_code == 429
        assert employee.post(BASE + '/close', json={'grant': next_grant}).status_code == 204
        assert len(requests) == 2
        with app.db() as db:
            assert not db.execute('SELECT token FROM voice_leases').fetchall()


def test_hosted_voice_disabled_and_expired(monkeypatch, clients):
    admin, _ = clients
    monkeypatch.delenv('JARVIS_HOSTED_VOICE_ENABLED', raising=False)
    assert admin.get(BASE).json() == {'enabled': False}
    assert admin.post(BASE + '/grant', json={'consent': True}).status_code == 503
    monkeypatch.setenv('JARVIS_HOSTED_VOICE_ENABLED', '1')
    monkeypatch.setenv('OPENAI_API_KEY', 'mock-only')
    grant = admin.post(BASE + '/grant', json={'consent': True}).json()['grant']
    with app.db() as db:
        db.execute('UPDATE voice_leases SET expires=0')
    assert admin.post(BASE + '/offer', json={'grant': grant, 'sdp': OFFER}).status_code == 409
