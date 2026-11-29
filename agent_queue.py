"""Durable queue for bounded, read-only agent tasks."""
import json
import logging
import os
import secrets
import signal
import time

from fastapi import Depends, HTTPException

from agent_orchestration import TaskRequest, active_manager, execute_task
from agent_tools import allowed_modules, profile_department
from integrations import config, enabled
from runtime_health import heartbeat

ATTEMPTS = 2
LEASE_SECONDS = 180
MAX_PENDING = 5


def writer_lock(db):
    if getattr(db, 'dialect', '') == 'postgresql':
        return ' FOR UPDATE'
    db.execute('BEGIN IMMEDIATE')
    return ''


def claim(m, now):
    token = secrets.token_urlsafe(24)
    with m.db() as db:
        lock = writer_lock(db)
        expired = db.execute('''UPDATE agent_jobs SET status='interrupted',prompt=NULL,
            lease_token=NULL,lease_until=NULL WHERE status='running' AND lease_until<=?
            AND attempts>=? RETURNING id,actor,task_id''', (now, ATTEMPTS)).fetchall()
        for row in expired:
            interrupt_task(m, db, row['task_id'])
            m.audit(db, row['actor'], 'agent.job_interrupted', {'job_id': row['id']})
        waiter = db.execute('''SELECT id,actor,profile_id,prompt,attempts,task_id,status FROM agent_jobs
            WHERE attempts<? AND ((status='queued' AND available_at<=?)
                OR (status='running' AND lease_until<=?))
            ORDER BY id LIMIT 1''' + (lock + ' SKIP LOCKED' if lock else ''),
            (ATTEMPTS, now, now)).fetchone()
        if not waiter:
            return None
        if waiter['status'] == 'running':
            interrupt_task(m, db, waiter['task_id'])
            m.audit(db, waiter['actor'], 'agent.job_recovered', {'job_id': waiter['id']})
        db.execute('''UPDATE agent_jobs SET status='running',attempts=attempts+1,
            lease_token=?,lease_until=?,task_id=NULL WHERE id=?''', (token, now + LEASE_SECONDS, waiter['id']))
        return dict(waiter, lease_token=token, attempts=waiter['attempts'] + 1)


def interrupt_task(m, db, task):
    if task:
        db.execute("UPDATE agent_tasks SET status='interrupted',updated=? WHERE id=? AND status='running'",
                   (m.now(), task))


def finish(m, job, result, now):
    status = result['status']
    retry = status == 'provider_error' and job['attempts'] < ATTEMPTS
    summary = json.dumps(archive_results(m, result.get('results', []))) if not retry else None
    with m.db() as db:
        changed = db.execute('''UPDATE agent_jobs SET status=?,available_at=?,lease_token=NULL,
            lease_until=NULL,task_id=?,result=?,prompt=CASE WHEN ?=1 THEN prompt ELSE NULL END
            WHERE id=? AND lease_token=? AND status='running' ''',
            ('queued' if retry else status, now + 30 if retry else now, result.get('id'), summary,
             int(retry), job['id'], job['lease_token'])).rowcount
        if changed:
            m.audit(db, job['actor'], 'agent.job_retry' if retry else 'agent.job_finished',
                    {'job_id': job['id'], 'status': status, 'attempts': job['attempts']})
        return bool(changed)


def source_digest(m, title, excerpt):
    return m.digest(json.dumps([title, excerpt], ensure_ascii=False))


def archive_results(m, results):
    output = []
    for step in results:
        tool, result = step['tool'], step['result']
        saved = {'tool': tool, 'result_size': len(result)}
        if tool == 'record_summary' and 'module' in step:
            saved.update(module=step['module'], counts=result)
        if tool == 'knowledge_lookup':
            saved['sources'] = [
                {'id': row['id'], 'digest': source_digest(m, row['title'], row['excerpt'])}
                for row in result
            ]
        output.append(saved)
    return output


def read_results(m, db, job, user):
    if not job['result']:
        return None
    steps = json.loads(job['result'])
    modules = allowed_modules(m, profile_department(db, job['profile_id']), user)
    output = []
    for step in steps:
        if step['tool'] == 'record_summary' and step.get('module') in modules:
            output.append(step)
        elif step['tool'] == 'knowledge_lookup':
            visible = []
            for source in step.get('sources', []):
                row = db.execute("SELECT id,title,body FROM documents WHERE id=? AND visibility='staff'",
                                 (source['id'],)).fetchone()
                if row and source_digest(m, row['title'], row['body'][:1200]) == source['digest']:
                    visible.append({'id': row['id'], 'title': row['title'], 'excerpt': row['body'][:1200]})
            output.append({'tool': 'knowledge_lookup', 'result_size': len(visible), 'sources': visible})
    return output


def run_one(m):
    enabled('JARVIS_AGENT_MODEL_ENABLED')
    enabled('JARVIS_AI_ENABLED')
    config('OPENAI_API_KEY', 'OPENAI_MODEL')
    job = claim(m, int(time.time()))
    if not job:
        return False
    try:
        with m.db() as db:
            user = active_manager(m, db, job['actor'])
        def associate(db, task):
            attached = db.execute("""UPDATE agent_jobs SET task_id=? WHERE id=? AND status='running'
                AND lease_token=?""", (task, job['id'], job['lease_token']))
            if attached.rowcount != 1:
                raise HTTPException(409, 'Agent lease is no longer current')

        result = execute_task(m, job['profile_id'], job['prompt'], user, associate)
    except HTTPException as error:
        result = {'status': 'provider_error' if error.status_code == 503 else 'tool_denied'}
    finish(m, job, result, int(time.time()))
    return True


def install(m):
    @m.app.post('/api/agent-profiles/{pid}/jobs', status_code=202)
    def enqueue(pid: int, task: TaskRequest, user=Depends(m.perm('manage'))):
        with m.db() as db:
            lock = writer_lock(db)
            db.execute('SELECT id FROM users WHERE id=?' + lock, (user['id'],)).fetchone()
            active_manager(m, db, user['id'])
            profile_department(db, pid)
            pending = db.execute("""SELECT count(*) FROM agent_jobs
                WHERE actor=? AND status IN ('queued','running')""", (user['id'],)).fetchone()[0]
            if pending >= MAX_PENDING:
                raise HTTPException(429, 'Too many pending agent jobs')
            job = db.execute('''INSERT INTO agent_jobs(profile_id,actor,prompt,status,available_at)
                VALUES(?,?,?,'queued',?)''', (pid, user['id'], task.prompt, int(time.time()))).lastrowid
            m.audit(db, user['id'], 'agent.job_queued', {'job_id': job, 'profile_id': pid})
        return {'id': job, 'status': 'queued'}

    @m.app.get('/api/agent-jobs/{job_id}')
    def poll(job_id: int, user=Depends(m.perm('manage'))):
        with m.db() as db:
            row = db.execute('''SELECT id,profile_id,status,attempts,task_id,result FROM agent_jobs
                WHERE id=? AND actor=?''', (job_id, user['id'])).fetchone()
            if not row:
                raise HTTPException(404, 'Agent job not found')
            return dict(row, result=read_results(m, db, row, active_manager(m, db, user['id'])))

    m.voice_services.update(agent_queue=enqueue, agent_status=poll)


def supervise(m):
    stopping = False

    def stop(*args):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    while not stopping:
        path = os.getenv('JARVIS_AGENT_STATUS_FILE') if os.getenv('JARVIS_AGENT_MODEL_ENABLED') == '1' else None
        heartbeat(path, 'ok')
        try:
            worked = run_one(m)
        except HTTPException as error:
            heartbeat(path, 'failed')
            logging.warning('Agent worker configuration unavailable (HTTP %s)', error.status_code)
            time.sleep(15)
        else:
            if not worked:
                time.sleep(2)


if __name__ == '__main__':
    import app
    import sys

    if sys.argv[1:] == ['--supervise']:
        supervise(app)
    else:
        run_one(app)
