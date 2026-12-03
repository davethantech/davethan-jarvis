import httpx
from fastapi.testclient import TestClient

import notification_relay
import workflow_delivery
from test_app import clients, m


def configure(monkeypatch, handler):
    for key, value in {
        'JARVIS_NOTIFICATION_RELAY_ENABLED': '1',
        'JARVIS_NOTIFICATION_RELAY_URL': 'https://relay.test.invalid/notice',
        'JARVIS_NOTIFICATION_RELAY_HOST': 'relay.test.invalid',
        'JARVIS_NOTIFICATION_RELAY_TOKEN': 'synthetic-fixture-token-only',
        'JARVIS_NOTIFICATION_INSTANCE': 'fixture-instance',
    }.items():
        monkeypatch.setenv(key, value)
    original = httpx.Client
    monkeypatch.setattr(notification_relay.httpx, 'Client',
                        lambda **options: original(transport=httpx.MockTransport(handler), **options))


def test_workflow_relay_has_stable_key_and_redacted_payload(clients, monkeypatch):
    admin, employee = clients
    requests = []

    def provider(request):
        requests.append(request)
        assert request.url.host == 'relay.test.invalid'
        assert b'private' not in request.content
        if len(requests) == 1:
            return httpx.Response(502)
        return httpx.Response(200, json={'idempotency_key': request.headers['Idempotency-Key']})

    configure(monkeypatch, provider)
    monkeypatch.setenv('JARVIS_WORKFLOW_DELIVERY_ENABLED', '1')
    with m.db() as db:
        run_id = db.execute('''INSERT INTO workflow_runs(workflow,actor,result,created)
            VALUES('WF07',NULL,?,?)''', ('private', m.now())).lastrowid
        workflow_delivery.enqueue(db, run_id)
    assert workflow_delivery.dispatch(m)
    assert not workflow_delivery.dispatch(m)
    with m.db() as db:
        db.execute('UPDATE workflow_deliveries SET next_attempt=0')
    assert workflow_delivery.dispatch(m)
    assert not workflow_delivery.dispatch(m)
    assert requests[0].headers['Idempotency-Key'] == requests[1].headers['Idempotency-Key']
    assert admin.get('/api/operations/queue-health').json()['workflow_deliveries'] == {'delivered': 1}
    assert employee.get('/api/operations/queue-health').status_code == 403


def test_approved_relay_retries_ambiguous_response_with_same_key(clients, monkeypatch):
    admin, _ = clients
    m.bootstrap('relay-reviewer@test.invalid', 'fixture-password-1234', 'leadership')
    reviewer = TestClient(m.app)
    login = reviewer.post('/api/login', json={
        'email': 'relay-reviewer@test.invalid', 'password': 'fixture-password-1234',
    })
    reviewer.headers['X-CSRF-Token'] = login.json()['csrf']
    keys = []

    def provider(request):
        keys.append(request.headers['Idempotency-Key'])
        return httpx.Response(200, json={'idempotency_key': keys[-1] if len(keys) > 1 else 'unexpected'})

    configure(monkeypatch, provider)
    notice = admin.post('/api/approval-actions/notification', json={'category': 'staging_acceptance'}).json()
    path = f"/api/approvals/{notice['id']}"
    assert admin.post(path + '/execute').status_code == 409
    assert keys == []
    item = reviewer.get('/api/approvals').json()[0]
    assert reviewer.post(path + '/decision', json={'decision': 'approved',
                         'payload_hash': item['payload_hash']}).status_code == 200
    assert admin.post(path + '/execute').status_code == 502
    assert admin.post(path + '/execute').json()['status'] == 'executed'
    assert admin.post(path + '/execute').json()['repeated']
    assert len(keys) == 2 and keys[0] == keys[1]
