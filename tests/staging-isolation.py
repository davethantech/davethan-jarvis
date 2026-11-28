"""Exercise two application processes with distinct PostgreSQL databases."""
import json
import os
import secrets
import subprocess
import sys


PROBE = r"""
import json, os
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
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
        # Exercise concurrent reads and first-delivery/duplicate write contention.
        worker = {'Authorization': 'Bearer ' + os.environ['JARVIS_REPORT_WORKER_TOKEN']}
        def exercise(index):
            start = perf_counter()
            if index % 2:
                response = client.get('/api/knowledge/ranked?q=orchid')
                assert len(response.json()) == 1
                report = None
            else:
                response = client.post('/api/automation/reports/WF01', headers=worker)
                report = response.json()
            assert response.status_code == 200
            return report, perf_counter() - start
        started = perf_counter()
        results = []
        with ThreadPoolExecutor(max_workers=16) as executor:
            while not results or perf_counter() - started < 20:
                results.extend(executor.map(exercise, range(512)))
        reports = [report for report, elapsed in results if report]
        assert len({report['run_id'] for report in reports}) == 1
        assert sum(report['status'] == 'available' for report in reports) == 1
        durations = sorted(elapsed for report, elapsed in results)
        print(json.dumps({'session': session, 'requests': len(results),
                          'seconds': round(perf_counter() - started, 1),
                          'p95_ms': round(durations[(len(durations) * 95 - 1) // 100] * 1000, 1)}))
    else:
        assert client.get('/api/knowledge/ranked?q=orchid').json() == []
        assert not client.get('/api/audit?event=document.created').json()
        print(json.dumps({'session': session}))
"""


def probe(db, hostname, payload):
    tenant = db.rsplit('_', 1)[1]
    env = dict(os.environ, JARVIS_DATABASE_URL=f'dbname={db}',
               JARVIS_ALLOWED_HOSTS=hostname, JARVIS_SECURE_COOKIE='1',
               JARVIS_REPORT_WORKER_TOKEN=secrets.token_urlsafe(32), PGUSER=f'jarvis_{tenant}',
               PGPASSWORD=os.environ[f'JARVIS_{tenant.upper()}_FIXTURE_SECRET'])
    if tenant == 'beta':
        env['JARVIS_AUDIT_HMAC_KEY'] = secrets.token_urlsafe(32)
    result = subprocess.run([sys.executable, '-c', PROBE], env=env,
                            input=json.dumps(payload), text=True,
                            stdout=subprocess.PIPE, check=True)
    return json.loads(result.stdout)


if __name__ == '__main__':
    import psycopg

    try:
        psycopg.connect(dbname='jarvis_staging_beta', user='jarvis_alpha',
                        password=os.environ['JARVIS_ALPHA_FIXTURE_SECRET']).close()
    except psycopg.OperationalError as error:
        assert 'permission denied for database' in str(error)
    else:
        raise AssertionError('Alpha database role must not connect to Beta')
    password = secrets.token_urlsafe(24)
    alpha = probe('jarvis_staging_alpha', 'alpha.test.invalid', {'password': password})
    probe('jarvis_staging_beta', 'beta.test.invalid',
          {'password': password, 'other_session': alpha['session']})
    print('Independent PostgreSQL tenant instances verified.')
    print(f"{alpha['requests']} requests across 16 threads in {alpha['seconds']} s, p95 {alpha['p95_ms']} ms.")
