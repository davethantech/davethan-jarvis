import json
import secrets

import pytest
from test_app import clients


def test_rate_limit_counts_authenticated_replays(clients, monkeypatch):
    admin, _ = clients
    token = secrets.token_urlsafe(32)
    monkeypatch.setenv('JARVIS_OBSERVATION_WORKER_TOKEN', token)
    monkeypatch.setenv('JARVIS_OBSERVATION_RATE_LIMIT', '2')
    payload = {'workflow': 'WF03', 'event_id': 'fixture.rate', 'asset': 'Fixture', 'http_status': 200}
    args = {'json': payload, 'headers': {'Authorization': f'Bearer {token}'}}
    path = '/api/automation/observations'
    assert admin.post(path, **args).status_code == 200
    assert admin.post(path, **args).json()['status'] == 'already_processed'
    denied = admin.post(path, **args)
    assert denied.status_code == 429 and int(denied.headers['Retry-After']) > 0


@pytest.mark.parametrize('workflow,fields,expected', [
    ('WF03', {'http_status': None}, 'attention_required'),
    ('WF03', {'http_status': 204}, 'recorded'),
    ('WF06', {'outcome': 'failure'}, 'attention_required'),
    ('WF06', {'outcome': 'cancelled'}, 'recorded'),
    ('WF13', {'outcome': 'corrupt'}, 'attention_required'),
    ('WF13', {'outcome': 'verified'}, 'recorded'),
    ('WF19', {'error_count': 25, 'window_minutes': 5}, 'attention_required'),
    ('WF19', {'error_count': 24, 'window_minutes': 5}, 'recorded'),
    ('WF02', {'state': 'healthy'}, 'recorded'),
    ('WF04', {'days_remaining': 30}, 'attention_required'),
    ('WF05', {'commits': 0, 'pull_requests': 1}, 'attention_required'),
    ('WF07', {'subject': 'Synthetic billing question'}, 'attention_required'),
    ('WF08', {'topic': 'support'}, 'attention_required'),
    ('WF09', {'days_remaining': -1, 'completed': True}, 'recorded'),
    ('WF10', {}, 'pending_approval'),
    ('WF11', {'impact': 'multiple_users', 'topic': 'technical'}, 'attention_required'),
    ('WF12', {'days_remaining': 7, 'completed': False}, 'attention_required'),
    ('WF14', {'days_remaining': 31, 'completed': False}, 'recorded'),
    ('WF16', {'severity': 'low'}, 'recorded'),
    ('WF17', {}, 'pending_approval'),
    ('WF18', {}, 'pending_approval'),
    ('WF20', {}, 'pending_approval'),
])
def test_observations(clients, monkeypatch, workflow, fields, expected):
    admin, employee = clients
    token = secrets.token_urlsafe(32)
    monkeypatch.setenv('JARVIS_OBSERVATION_WORKER_TOKEN', token)
    path = '/api/automation/observations'
    headers = {'Authorization': f'Bearer {token}'}
    event = {'workflow': workflow, 'event_id': 'fixture.1', 'asset': 'Test asset', **fields}

    assert employee.post(path, json=event).status_code == 401
    assert admin.post(path, headers=headers, json=dict(event, details='unexpected')).status_code == 422
    first = admin.post(path, headers=headers, json=event)
    assert first.status_code == 200
    assert first.json()['status'] == expected
    retry = admin.post(path, headers=headers, json=event)
    assert retry.json() == {'run_id': first.json()['run_id'], 'status': 'already_processed'}
    assert admin.post(path, headers=headers, json=dict(event, asset='Changed')).status_code == 409
    [run] = admin.get('/api/workflow-runs').json()
    result = json.loads(run['result'])
    assert bool(result['notification']) == (expected != 'recorded')
    assert 'subject' not in result['observation']
    approvals = admin.get('/api/approvals').json()
    assert len(approvals) == (1 if expected == 'pending_approval' else 0)
    if approvals:
        approval = approvals[0]
        assert approval['id'] == result['approval_id']
        assert employee.get('/api/approvals').json() == []
        decision = admin.post(f"/api/approvals/{approval['id']}/decision", json={
            'decision': 'approved', 'payload_hash': approval['payload_hash'],
        })
        assert decision.json() == {'status': 'approved', 'executed': False}
    assert employee.get('/api/workflow-runs').status_code == 403
    [audit] = [item for item in admin.get('/api/audit').json() if item['event'] == 'workflow.observation']
    assert 'Test asset' not in audit['details']
