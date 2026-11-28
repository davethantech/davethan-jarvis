import json
import secrets

import pytest
from test_app import clients


@pytest.mark.parametrize('workflow,fields,expected', [
    ('WF03', {'http_status': None}, 'attention_required'),
    ('WF03', {'http_status': 204}, 'recorded'),
    ('WF06', {'outcome': 'failure'}, 'attention_required'),
    ('WF06', {'outcome': 'cancelled'}, 'recorded'),
    ('WF13', {'outcome': 'corrupt'}, 'attention_required'),
    ('WF13', {'outcome': 'verified'}, 'recorded'),
    ('WF19', {'error_count': 25, 'window_minutes': 5}, 'attention_required'),
    ('WF19', {'error_count': 24, 'window_minutes': 5}, 'recorded'),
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
    assert bool(json.loads(run['result'])['notification']) == (expected == 'attention_required')
    assert employee.get('/api/workflow-runs').status_code == 403
    [audit] = [item for item in admin.get('/api/audit').json() if item['event'] == 'workflow.observation']
    assert 'Test asset' not in audit['details']
