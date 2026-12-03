"""Scheduled, idempotent reporting for a scoped n8n service identity."""
import hmac
import json
from credentials import secret
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer


REPORTS = {
    'WF01': ('Daily executive briefing', ('applications', 'repositories', 'projects', 'incidents'), 1),
    'WF15': ('Weekly management report', ('applications', 'projects', 'sales', 'finance'), 7),
}
bearer = HTTPBearer(auto_error=False)


def authenticate(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    token = secret('JARVIS_REPORT_WORKER_TOKEN')
    if len(token) < 32 or not token.isascii():
        raise HTTPException(503, 'Report worker disabled')
    if not credentials or not credentials.credentials.isascii() or not hmac.compare_digest(
        credentials.credentials, token
    ):
        raise HTTPException(401, 'Invalid report worker credentials')


def report_window(now, days):
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = day - timedelta(days=day.weekday()) if days == 7 else day
    return (end - timedelta(days=days)).isoformat(), end.isoformat()


def install(m):
    @m.app.post('/api/automation/reports/{workflow}', dependencies=[Depends(authenticate)])
    def run_report(workflow: str):
        if workflow not in REPORTS:
            raise HTTPException(404, 'Unknown scheduled report')
        name, kinds, days = REPORTS[workflow]
        now = datetime.now(timezone.utc)
        start, end = report_window(now, days)
        with m.db() as db:
            claimed = db.execute('''INSERT INTO scheduled_reports(workflow,period_start)
                VALUES(?,?) ON CONFLICT DO NOTHING''', (workflow, start))
            if claimed.rowcount == 0:
                previous = db.execute('''SELECT run_id FROM scheduled_reports
                    WHERE workflow=? AND period_start=?''', (workflow, start)).fetchone()
                return {'run_id': previous['run_id'], 'status': 'already_available'}

            counts = {}
            for kind in kinds:
                rows = db.execute('''SELECT status, count(*) AS total FROM records
                    WHERE kind=? AND created>=? AND created<? GROUP BY status ORDER BY status''',
                    (kind, start, end))
                counts[kind] = {row['status']: row['total'] for row in rows}
            result = {
                'name': name, 'period_start': start, 'period_end': end,
                'notification': f'{name} is available in workflow history.',
                'counts_by_current_status': counts,
            }
            run = db.execute('''INSERT INTO workflow_runs(workflow,actor,result,created)
                VALUES(?,NULL,?,?)''', (workflow, json.dumps(result), now.isoformat())).lastrowid
            from workflow_delivery import enqueue
            enqueue(db, run)
            db.execute('UPDATE scheduled_reports SET run_id=? WHERE workflow=? AND period_start=?',
                       (run, workflow, start))
            m.audit(db, None, 'workflow.scheduled_report', {
                'principal': 'report_worker', 'workflow': workflow, 'run_id': run,
            })
        return {'run_id': run, 'status': 'available'}
