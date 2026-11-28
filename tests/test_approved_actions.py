from fastapi.testclient import TestClient

from test_app import clients, m


def test_execution_requires_independent_approval_and_is_idempotent(clients):
    admin, employee = clients
    m.bootstrap('reviewer@test.invalid', 'fixture-password-1234', 'leadership')
    reviewer = TestClient(m.app)
    login = reviewer.post('/api/login', json={
        'email': 'reviewer@test.invalid', 'password': 'fixture-password-1234',
    })
    reviewer.headers['X-CSRF-Token'] = login.json()['csrf']
    record = admin.post('/api/records', json={'kind': 'projects', 'name': 'Fixture', 'status': 'open'}).json()
    change = {'kind': 'projects', 'record_id': record['id'], 'expected_status': 'open', 'new_status': 'closed'}
    request_path = '/api/approval-actions/record-status'
    assert employee.post(request_path, json=change).status_code == 403
    approval_id = admin.post(request_path, json=change).json()['id']
    path = f'/api/approvals/{approval_id}'
    assert admin.post(path + '/execute').status_code == 409
    [pending] = reviewer.get('/api/approvals').json()
    decision = {'decision': 'approved', 'payload_hash': pending['payload_hash']}
    assert admin.post(path + '/decision', json=decision).status_code == 403
    assert reviewer.post(path + '/decision', json=decision).status_code == 200
    assert reviewer.post(path + '/execute').status_code == 403
    assert admin.post(path + '/execute').json()['repeated'] is False
    assert admin.post(path + '/execute').json()['repeated'] is True
    assert admin.get('/api/records/projects').json()[0]['status'] == 'closed'
    assert len(admin.get('/api/audit?event=approval.executed').json()) == 1
    with m.db() as db:
        db.execute("UPDATE users SET role='employee' WHERE email=?", ('reviewer@test.invalid',))
    assert admin.post(path + '/execute').status_code == 403


def test_failed_delivery_retry_requires_review_and_does_not_duplicate(clients):
    admin, employee = clients
    with m.db() as db:
        run = db.execute("""INSERT INTO workflow_runs(workflow,actor,result,created)
            VALUES('WF02',NULL,'{}',?)""", (m.now(),)).lastrowid
        db.execute("INSERT INTO workflow_deliveries VALUES(?,4,'failed',0)", (run,))
    m.bootstrap('retry-reviewer@test.invalid', 'fixture-password-1234', 'leadership')
    reviewer = TestClient(m.app)
    login = reviewer.post('/api/login', json={
        'email': 'retry-reviewer@test.invalid', 'password': 'fixture-password-1234',
    })
    reviewer.headers['X-CSRF-Token'] = login.json()['csrf']
    route = '/api/approval-actions/retry-delivery'
    assert employee.post(route, json={'run_id': run}).status_code == 403
    approval = admin.post(route, json={'run_id': run}).json()['id']
    path = f'/api/approvals/{approval}'
    assert admin.post(path + '/execute').status_code == 409
    pending = reviewer.get('/api/approvals').json()[0]
    assert reviewer.post(path + '/decision', json={'decision': 'approved',
                         'payload_hash': pending['payload_hash']}).status_code == 200
    assert admin.post(path + '/execute').json()['repeated'] is False
    assert admin.post(path + '/execute').json()['repeated'] is True
    with m.db() as db:
        row = db.execute('SELECT state,attempts FROM workflow_deliveries WHERE run_id=?', (run,)).fetchone()
        assert (row['state'], row['attempts']) == ('queued', 0)
