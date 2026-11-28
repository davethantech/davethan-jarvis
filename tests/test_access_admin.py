from test_app import clients


def test_role_management_revokes_sessions_and_audits(clients):
    admin, employee = clients
    path = '/api/admin/users'
    assert employee.get(path).status_code == 403
    users = admin.get(path).json()
    assert set(users[0]) == {'id', 'email', 'role', 'active'}
    admin_id = admin.get('/api/me').json()['id']
    employee_id = employee.get('/api/me').json()['id']
    assert admin.patch(f'{path}/{admin_id}/role', json={'role': 'employee'}).status_code == 409
    assert employee.patch(f'{path}/{employee_id}/role', json={'role': 'admin'}).status_code == 403
    assert admin.patch(f'{path}/{employee_id}/role', json={'role': 'leadership'}).json()['changed']
    assert employee.get('/api/me').status_code == 401
    [entry] = admin.get('/api/audit?event=user.role_changed').json()
    assert entry['actor'] == admin_id
