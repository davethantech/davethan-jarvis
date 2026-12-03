from datetime import datetime, timezone
import json
import secrets

from test_app import clients, m
import business_reports


def test_report_scope_period_history_and_idempotency(clients, monkeypatch):
    admin, employee = clients
    token = secrets.token_urlsafe(32)
    monkeypatch.setenv('JARVIS_REPORT_WORKER_TOKEN', token)
    authorized = {'Authorization': f'Bearer {token}'}
    route = '/api/automation/reports/'

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz):
            return cls(2026, 11, 30, 8, tzinfo=timezone.utc)

    monkeypatch.setattr(business_reports, 'datetime', FixedClock)
    with m.db() as db:
        for kind, created in [
            ('applications', '2026-11-29T12:00:00+00:00'),
            ('finance', '2026-11-26T12:00:00+00:00'),
            ('finance', '2026-11-30T00:00:00+00:00'),
        ]:
            db.execute('INSERT INTO records(kind,name,status,notes,created) VALUES(?,?,?,?,?)',
                       (kind, 'Fixture', 'open', 'Private note', created))

    assert employee.post(route + 'WF01').status_code == 401
    assert admin.post(route + 'WF20', headers=authorized).status_code == 404
    first = admin.post(route + 'WF01', headers=authorized).json()
    assert first['status'] == 'available'
    assert admin.post(route + 'WF01', headers=authorized).json() == {
        'run_id': first['run_id'], 'status': 'already_available',
    }
    assert admin.post(route + 'WF15', headers=authorized).status_code == 200
    runs = {row['workflow']: json.loads(row['result']) for row in admin.get('/api/workflow-runs').json()}
    assert len(admin.get('/api/workflow-runs').json()) == 2
    assert runs['WF01']['counts_by_current_status']['applications'] == {'open': 1}
    assert 'finance' not in runs['WF01']['counts_by_current_status']
    assert runs['WF15']['counts_by_current_status']['finance'] == {'open': 1}
    assert 'Private note' not in json.dumps(runs)
    assert employee.get('/api/workflow-runs').status_code == 403
    assert sum(item['event'] == 'workflow.scheduled_report' for item in admin.get('/api/audit').json()) == 2
