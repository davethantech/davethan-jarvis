"""Transactional outbox for minimal workflow notifications."""
import os
import logging
import time

from fastapi import HTTPException

from approved_actions import lock_suffix
from notification_relay import deliver
from runtime_health import health, heartbeat


def enqueue(db, run_id):
    if os.getenv('JARVIS_WORKFLOW_DELIVERY_ENABLED') == '1':
        db.execute("""INSERT INTO workflow_deliveries(run_id,attempts,state,next_attempt)
            VALUES(?,0,'queued',?)""", (run_id, int(time.time())))


def dispatch(m):
    if os.getenv('JARVIS_WORKFLOW_DELIVERY_ENABLED') != '1':
        return False
    from production_readiness import require_actions_enabled
    require_actions_enabled(m)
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
        if state == 'failed':
            logging.error('Workflow notification exhausted delivery attempts (run %s)', item['run_id'])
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
            failed_runs = [row['run_id'] for row in db.execute('''SELECT run_id FROM workflow_deliveries
                WHERE state='failed' ORDER BY run_id DESC LIMIT 20''')]
        services = {
            'agent': health(os.getenv('JARVIS_AGENT_STATUS_FILE'), 180)
                     if os.getenv('JARVIS_AGENT_MODEL_ENABLED') == '1' else {'status': 'unconfigured'},
            'delivery': health(os.getenv('JARVIS_DELIVERY_STATUS_FILE'), 180)
                        if os.getenv('JARVIS_WORKFLOW_DELIVERY_ENABLED') == '1' else {'status': 'unconfigured'},
            'archive': health(os.getenv('JARVIS_ARCHIVE_STATUS_FILE'), 7200),
            'backup': health(os.getenv('JARVIS_BACKUP_STATUS_FILE'), 108000),
            'recovery': health(os.getenv('JARVIS_RECOVERY_STATUS_FILE'), 604800),
        }
        stale = any(item['status'] not in {'ok', 'unconfigured'} for item in services.values())
        return {'status': 'degraded' if overdue or deliveries.get('failed') or stale else 'ok',
                'services': services,
                'failed_delivery_runs': failed_runs,
                'workflow_deliveries': deliveries, 'agent_jobs': agents, 'expired_agent_leases': overdue}

    m.voice_services['health'] = queue_health


if __name__ == '__main__':
    import app

    path = os.getenv('JARVIS_DELIVERY_STATUS_FILE') if os.getenv('JARVIS_WORKFLOW_DELIVERY_ENABLED') == '1' else None
    try:
        for _ in range(20):
            if not dispatch(app):
                break
    except Exception:
        heartbeat(path, 'failed')
        raise
    heartbeat(path, 'ok')
