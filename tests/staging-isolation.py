"""Exercise two application processes with distinct PostgreSQL databases."""
import json
import os
import secrets
import subprocess
import sys


PROBE = r"""
import json, os
from fastapi.testclient import TestClient
import app

payload = json.loads(input())
app.bootstrap('admin@synthetic.invalid', payload['password'])
host = os.environ['JARVIS_ALLOWED_HOSTS']
with TestClient(app.app, base_url='https://' + host) as client:
    if 'other_session' in payload:
        assert client.get('/api/me', headers={
            'Cookie': 'jarvis_session=' + payload['other_session'],
        }).status_code == 401
        assert client.get('/api/health', headers={'Host': 'alpha.test.invalid'}).status_code == 400
    login = client.post('/api/login', json={
        'email': 'admin@synthetic.invalid', 'password': payload['password'],
    })
    assert login.status_code == 200
    session = client.cookies['jarvis_session']
    client.headers['X-CSRF-Token'] = login.json()['csrf']
    if 'other_session' not in payload:
        assert client.post('/api/documents', json={
            'title': 'Alpha Orchid', 'body': 'Synthetic company document.',
        }).status_code == 200
        assert client.get('/api/knowledge/ranked?q=orchid').json()
    else:
        assert client.get('/api/knowledge/ranked?q=orchid').json() == []
        assert not client.get('/api/audit?event=document.created').json()
    print(json.dumps({'session': session}))
"""


def probe(db, hostname, payload):
    env = dict(os.environ, JARVIS_DATABASE_URL=f'dbname={db}',
               JARVIS_ALLOWED_HOSTS=hostname, JARVIS_SECURE_COOKIE='1')
    result = subprocess.run([sys.executable, '-c', PROBE], env=env,
                            input=json.dumps(payload), text=True,
                            stdout=subprocess.PIPE, check=True)
    return json.loads(result.stdout)


if __name__ == '__main__':
    password = secrets.token_urlsafe(24)
    alpha = probe('jarvis_staging_alpha', 'alpha.test.invalid', {'password': password})
    probe('jarvis_staging_beta', 'beta.test.invalid',
          {'password': password, 'other_session': alpha['session']})
    print('Independent PostgreSQL tenant instances verified.')
