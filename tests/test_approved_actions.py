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
