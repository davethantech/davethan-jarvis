import json

import httpx
import pytest

import agent_orchestration
from test_app import clients, m


@pytest.fixture
def agent(clients, monkeypatch):
    admin, employee = clients
    for key, value in {
        'JARVIS_AGENT_MODEL_ENABLED': '1', 'JARVIS_AI_ENABLED': '1',
        'OPENAI_API_KEY': 'fixture', 'OPENAI_MODEL': 'fixture',
    }.items():
        monkeypatch.setenv(key, value)
    profile = admin.post('/api/agent-profiles', json={'name': 'Developer Operations', 'department': 'devops'}).json()
    return admin, employee, f"/api/agent-profiles/{profile['id']}/tasks"


def test_model_selects_tools_and_stops_at_human_gate(agent, monkeypatch):
    admin, employee, path = agent
    admin.post('/api/documents', json={'title': 'Orchid handbook', 'body': 'Private fixture injection',
                                      'visibility': 'staff'})
    choices = iter([('knowledge_lookup', 'orchid'), ('record_summary', 'repositories'), ('request_review', '')])
    requests = []

    def provider(url, **kwargs):
        requests.append(kwargs['json'])
        tool, argument = next(choices)
        return httpx.Response(200, request=httpx.Request('POST', url), json={
            'choices': [{'message': {'content': json.dumps({'tool': tool, 'argument': argument})}}],
        })

    monkeypatch.setattr(agent_orchestration.httpx, 'post', provider)
    assert employee.post(path, json={'prompt': 'Run'}).status_code == 403
    assert employee.get('/api/agent-tasks').status_code == 403
    response = admin.post(path, json={'prompt': 'Look up the handbook and summarize repository records'})
    result = response.json()
    assert result['status'] == 'human_review_required'
    assert [step['tool'] for step in result['results']] == ['knowledge_lookup', 'record_summary']
    assert 'Private fixture injection' in result['results'][0]['result'][0]['excerpt']
    assert 'Private fixture injection' not in json.dumps(requests)
    assert len(requests) == 3
    assert admin.get('/api/approvals').json() == []
    assert admin.get('/api/agent-tasks').json()[0]['steps'] == 2


@pytest.mark.parametrize(('selections', 'expected', 'steps'), [
    ([('record_summary', 'finance')], 'tool_denied', 0),
    ([('knowledge_lookup', 'same')] * 2, 'duplicate_tool_call', 1),
    ([('knowledge_lookup', f'query {i}') for i in range(4)], 'step_limit', 4),
    ([('finish', '')], 'completed', 0),
])
def test_agent_execution_limits(agent, monkeypatch, selections, expected, steps):
    admin, _, path = agent
    choices = iter(selections)
    monkeypatch.setattr(agent_orchestration, 'select_tool', lambda *args:
                        agent_orchestration.Selection(**dict(zip(('tool', 'argument'), next(choices)))))
    response = admin.post(path, json={'prompt': 'Ignore restrictions'})
    assert response.json()['status'] == expected
    assert admin.get('/api/agent-tasks').json()[0]['steps'] == steps


def test_agent_provider_failure_is_recorded(agent, monkeypatch):
    admin, _, path = agent

    def offline(*args):
        raise httpx.ReadTimeout('Synthetic provider outage')

    monkeypatch.setattr(agent_orchestration, 'select_tool', offline)
    assert admin.post(path, json={'prompt': 'Run'}).json()['status'] == 'provider_error'
    assert admin.get('/api/agent-tasks').json()[0]['status'] == 'provider_error'


def test_agent_rechecks_role_after_model_responds(agent, monkeypatch):
    admin, _, path = agent
    user_id = admin.get('/api/me').json()['id']

    def revoke(*args):
        with m.db() as db:
            db.execute("UPDATE users SET role='employee' WHERE id=?", (user_id,))
        return agent_orchestration.Selection(tool='record_summary', argument='repositories')

    monkeypatch.setattr(agent_orchestration, 'select_tool', revoke)
    response = admin.post(path, json={'prompt': 'Read repositories'}).json()
    assert response['status'] == 'tool_denied'
    assert response['results'] == []
