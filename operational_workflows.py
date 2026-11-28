"""Process authenticated observations from isolated monitoring systems."""
import hmac
import json
import os
from typing import Annotated, Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from business_reports import bearer
from fastapi.security import HTTPAuthorizationCredentials


class Observation(BaseModel):
    model_config = ConfigDict(extra='forbid')
    event_id: str = Field(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9._:-]+$')
    asset: str = Field(min_length=1, max_length=120)


class Website(Observation):
    workflow: Literal['WF03']
    http_status: Annotated[int, Field(strict=True, ge=100, le=599)] | None


class Deployment(Observation):
    workflow: Literal['WF06']
    outcome: Literal['success', 'failure', 'cancelled']


class Backup(Observation):
    workflow: Literal['WF13']
    outcome: Literal['verified', 'missing', 'corrupt', 'failed']


class ApplicationError(Observation):
    workflow: Literal['WF19']
    error_count: Annotated[int, Field(strict=True, ge=0, le=10_000_000)]
    window_minutes: Annotated[int, Field(strict=True, ge=1, le=60)]


Event = Annotated[Website | Deployment | Backup | ApplicationError, Field(discriminator='workflow')]


def classify(event):
    if isinstance(event, Website):
        failed = event.http_status is None or not 200 <= event.http_status < 400
        return 'Website availability', failed, 'Website check failed'
    if isinstance(event, Deployment):
        return 'Deployment failure notification', event.outcome == 'failure', 'Deployment failed'
    if isinstance(event, Backup):
        return 'Backup verification', event.outcome != 'verified', 'Backup verification failed'
    return 'Application error monitoring', event.error_count >= event.window_minutes * 5, 'Application error rate exceeded'


def ingest_identity(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    token = os.getenv('JARVIS_OBSERVATION_WORKER_TOKEN', '')
    if len(token) < 32 or not token.isascii():
        raise HTTPException(503, 'Observation worker disabled')
    if not credentials or not credentials.credentials.isascii() or not hmac.compare_digest(
        credentials.credentials, token
    ):
        raise HTTPException(401, 'Invalid observation worker credentials')


def install(m):
    @m.app.post('/api/automation/observations', dependencies=[Depends(ingest_identity)])
    def observe(event: Event):
        raw = event.model_dump_json()
        payload_hash = m.digest(raw)
        name, alert, message = classify(event)
        with m.db() as db:
            claimed = db.execute('''INSERT INTO workflow_events(workflow,event_id,payload_hash)
                VALUES(?,?,?) ON CONFLICT DO NOTHING''',
                (event.workflow, event.event_id, payload_hash))
            if claimed.rowcount == 0:
                previous = db.execute('''SELECT payload_hash,run_id FROM workflow_events
                    WHERE workflow=? AND event_id=?''', (event.workflow, event.event_id)).fetchone()
                if previous['payload_hash'] != payload_hash:
                    raise HTTPException(409, 'Event ID already used with different data')
                return {'run_id': previous['run_id'], 'status': 'already_processed'}
            result = {
                'name': name,
                'observation': event.model_dump(),
                'notification': message if alert else None,
                'status': 'attention_required' if alert else 'recorded',
            }
            created = db.execute('''INSERT INTO workflow_runs(workflow,actor,result,created)
                VALUES(?,NULL,?,?)''', (event.workflow, json.dumps(result), m.now()))
            run = created.lastrowid
            db.execute('UPDATE workflow_events SET run_id=? WHERE workflow=? AND event_id=?',
                       (run, event.workflow, event.event_id))
            m.audit(db, None, 'workflow.observation', {
                'principal': 'observation_worker', 'workflow': event.workflow,
                'run_id': run, 'status': result['status'],
            })
        return {'run_id': run, 'status': result['status']}
