"""Kill a real worker process, then drain its durable queue with two workers."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time


WORKER = r"""
import sys, time
from agent_orchestration import Selection
import agent_orchestration
import agent_queue
import app

def provider(*args):
    if sys.argv[1] == 'crash':
        print('claimed', flush=True)
        time.sleep(90)
    time.sleep(0.5)
    return Selection(tool='finish', argument='')

agent_orchestration.select_tool = provider
while agent_queue.run_one(app):
    pass
"""


def main():
    with tempfile.TemporaryDirectory() as directory:
        os.environ.update(JARVIS_DB=str(Path(directory) / 'worker.db'), JARVIS_DATABASE_URL='',
                          JARVIS_AGENT_MODEL_ENABLED='1', JARVIS_AI_ENABLED='1',
                          OPENAI_API_KEY='fixture', OPENAI_MODEL='fixture',
                          JARVIS_AGENT_DAILY_CALLS='200')
        import app

        app.bootstrap('worker@test.invalid', secrets.token_urlsafe(20))
        with app.db() as db:
            actor = db.execute('SELECT id FROM users').fetchone()['id']
            profile = db.execute("INSERT INTO agent_profiles(name,department,created) VALUES('Fixture','operations',?)",
                                 (app.now(),)).lastrowid
            for _ in range(80):
                db.execute("""INSERT INTO agent_jobs(profile_id,actor,prompt,status,available_at)
                    VALUES(?,?,'synthetic','queued',0)""", (profile, actor))
        with subprocess.Popen([sys.executable, '-c', WORKER, 'crash'], text=True,
                              stdout=subprocess.PIPE) as process:
            try:
                assert process.stdout.readline().strip() == 'claimed'
            finally:
                process.kill()
                process.wait(timeout=10)
        with app.db() as db:
            [claimed] = db.execute("SELECT id FROM agent_jobs WHERE status='running'").fetchall()
            db.execute('UPDATE agent_jobs SET lease_until=0 WHERE id=?', (claimed['id'],))
        started = time.perf_counter()
        workers = [subprocess.Popen([sys.executable, '-c', WORKER, 'recover']) for _ in range(2)]
        try:
            assert all(process.wait(timeout=90) == 0 for process in workers)
        finally:
            for process in workers:
                if process.poll() is None:
                    process.kill()
                    process.wait()
        with app.db() as db:
            rows = db.execute('SELECT id,status,attempts,task_id,prompt FROM agent_jobs').fetchall()
            assert len(rows) == 80
            assert all(row['status'] == 'completed' and row['prompt'] is None for row in rows)
            assert len({row['task_id'] for row in rows}) == 80
            assert sum(row['attempts'] for row in rows) == 81
            statuses = {row['status']: row['n'] for row in db.execute(
                'SELECT status, count(*) n FROM agent_tasks GROUP BY status')}
            assert statuses == {'completed': 80, 'interrupted': 1}
        print(json.dumps({'worker_jobs': 80, 'recovered_jobs': 1, 'seconds': round(time.perf_counter() - started, 2)}))


if __name__ == '__main__':
    main()
