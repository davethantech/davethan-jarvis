import base64

from test_app import clients


def fixture(name, body, **fields):
    return {'filename': name, 'content_base64': base64.b64encode(body).decode(), **fields}


def test_file_import_is_atomic_and_private_by_default(clients):
    admin, employee = clients
    files = [
        fixture('orchid.md', 'Orchid watering café'.encode(), visibility='staff'),
        fixture('archive.csv', b'confidential,orchid'),
    ]
    route = '/api/knowledge/import'
    assert employee.post(route, json={'files': files}).status_code == 403
    invalid = files + [fixture('../escape.txt', b'invalid')]
    assert admin.post(route, json={'files': invalid}).status_code == 422
    assert admin.get('/api/knowledge/ranked?q=orchid').json() == []
    assert admin.post(route, json={'files': files}).status_code == 200
    assert len(admin.get('/api/knowledge/ranked?q=orchid').json()) == 2
    [source] = employee.get('/api/knowledge/ranked?q=orchid').json()
    assert 'café' in source['excerpt']
    assert employee.post('/api/knowledge/reindex', json={'ids': [1]}).status_code == 403
