import agent_queue
from test_app import clients, m


def test_queue_recovers_expired_lease_and_fences_stale_worker(clients, monkeypatch):
    admin, employee = clients
    now = int(agent_queue.time.time())
    monkeypatch.setattr(agent_queue.time, 'time', lambda: now)
    profile = admin.post('/api/agent-profiles', json={'name': 'Fixture', 'department': 'operations'}).json()['id']
    route = f'/api/agent-profiles/{profile}/jobs'
    assert employee.post(route, json={'prompt': 'fixture'}).status_code == 403
    queued = admin.post(route, json={'prompt': 'fixture'})
    assert queued.status_code == 202
    first = agent_queue.claim(m, now)
    assert agent_queue.claim(m, now) is None
    resumed = agent_queue.claim(m, now + agent_queue.LEASE_SECONDS)
    assert resumed['id'] == first['id'] and resumed['attempts'] == 2
    assert not agent_queue.finish(m, first, {'status': 'completed'}, now + 200)
    doc = admin.post('/api/documents', json={'title': 'Fixture', 'body': 'private fixture'}).json()['id']
    assert agent_queue.finish(m, resumed, {'status': 'completed', 'results': [
        {'tool': 'knowledge_lookup', 'result': [{'id': doc, 'title': 'Fixture', 'excerpt': 'private fixture'}]},
        {'tool': 'record_summary', 'module': 'applications', 'result': {'active': 2}},
    ]}, now + 200)
    path = f"/api/agent-jobs/{queued.json()['id']}"
    assert admin.get(path).json()['status'] == 'completed'
    assert admin.get(path).json()['result'] == [
        {'tool': 'knowledge_lookup', 'result_size': 1, 'sources': [
            {'id': doc, 'title': 'Fixture', 'excerpt': 'private fixture'},
        ]},
        {'tool': 'record_summary', 'result_size': 1, 'module': 'applications', 'counts': {'active': 2}},
    ]
    with m.db() as db:
        db.execute("UPDATE documents SET visibility='admin' WHERE id=?", (doc,))
        assert 'private fixture' not in db.execute('SELECT result FROM agent_jobs').fetchone()['result']
    assert admin.get(path).json()['result'][0]['sources'] == []
    with m.db() as db:
        assert db.execute('SELECT prompt FROM agent_jobs').fetchone()['prompt'] is None


def test_provider_error_retries_once_and_then_stops(clients, monkeypatch):
    admin, _ = clients
    for key, value in {'JARVIS_AGENT_MODEL_ENABLED': '1', 'JARVIS_AI_ENABLED': '1',
                       'OPENAI_API_KEY': 'fixture', 'OPENAI_MODEL': 'fixture'}.items():
        monkeypatch.setenv(key, value)
    started = int(agent_queue.time.time())
    time = [started]
    monkeypatch.setattr(agent_queue.time, 'time', lambda: time[0])
    monkeypatch.setattr(agent_queue, 'execute_task', lambda *args: {'status': 'provider_error'})
    profile = admin.post('/api/agent-profiles', json={'name': 'Fixture', 'department': 'operations'}).json()['id']
    job = admin.post(f'/api/agent-profiles/{profile}/jobs', json={'prompt': 'test'}).json()['id']
    assert agent_queue.run_one(m)
    assert not agent_queue.run_one(m)
    time[0] += 30
    assert agent_queue.run_one(m)
    assert not agent_queue.run_one(m)
    assert admin.get(f'/api/agent-jobs/{job}').json()['status'] == 'provider_error'
