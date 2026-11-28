"""Transactional outbox for minimal workflow notifications."""
import os
import time

from fastapi import HTTPException

from approved_actions import lock_suffix
from notification_relay import deliver


def enqueue(db, run_id):
    if os.getenv('JARVIS_WORKFLOW_DELIVERY_ENABLED') == '1':
        db.execute("""INSERT INTO workflow_deliveries(run_id,attempts,state,next_attempt)
            VALUES(?,0,'queued',?)""", (run_id, int(time.time())))


def dispatch(m):
    if os.getenv('JARVIS_WORKFLOW_DELIVERY_ENABLED') != '1':
        return False
    now = int(time.time())
    with m.db() as db:
        lock = lock_suffix(db)
        item = db.execute("""SELECT d.run_id,d.attempts,r.workflow FROM workflow_deliveries d
            JOIN workflow_runs r ON r.id=d.run_id WHERE d.state='queued' AND d.next_attempt<=?
            ORDER BY d.run_id LIMIT 1""" + (' FOR UPDATE OF d SKIP LOCKED' if lock else ''),
            (now,)).fetchone()
        if not item:
            return False
        attempts = item['attempts'] + 1
        state = 'delivered'
        try:
            deliver('workflow', item['run_id'], {
                'workflow': item['workflow'], 'run_id': item['run_id'], 'kind': 'workflow_notice',
            })
        except HTTPException:
            state = 'failed' if attempts >= 4 else 'queued'
        db.execute('UPDATE workflow_deliveries SET state=?,attempts=?,next_attempt=? WHERE run_id=?',
                   (state, attempts, now + 30 * 2**(attempts - 1), item['run_id']))
        m.audit(db, None, 'workflow.delivery', {'run_id': item['run_id'], 'state': state, 'attempts': attempts})
    return True


def install(m):
    from fastapi import Depends

    @m.app.get('/api/operations/queue-health')
    def queue_health(user=Depends(m.perm('manage'))):
        with m.db() as db:
            deliveries = {row['state']: row['n'] for row in db.execute(
                'SELECT state,count(*) n FROM workflow_deliveries GROUP BY state')}
            agents = {row['status']: row['n'] for row in db.execute(
                'SELECT status,count(*) n FROM agent_jobs GROUP BY status')}
            overdue = db.execute("""SELECT count(*) FROM agent_jobs
                WHERE status='running' AND lease_until<=?""", (int(time.time()),)).fetchone()[0]
        return {'status': 'degraded' if overdue or deliveries.get('failed') else 'ok',
                'workflow_deliveries': deliveries, 'agent_jobs': agents, 'expired_agent_leases': overdue}


if __name__ == '__main__':
    import app

    for _ in range(20):
        if not dispatch(app):
            break
