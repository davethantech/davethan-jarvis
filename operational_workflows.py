"""Process authenticated observations from isolated monitoring systems."""
import hmac
import json
import os
import time
from credentials import secret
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


class Infrastructure(Observation):
    workflow: Literal['WF02']
    state: Literal['healthy', 'degraded', 'unreachable']


class Certificate(Observation):
    workflow: Literal['WF04']
    days_remaining: int = Field(strict=True, ge=-36500, le=36500)


class GitHubActivity(Observation):
    workflow: Literal['WF05']
    commits: int = Field(strict=True, ge=0, le=100000)
    pull_requests: int = Field(strict=True, ge=0, le=100000)


class IncomingEmail(Observation):
    workflow: Literal['WF07']
    subject: str = Field(min_length=1, max_length=300)


class Enquiry(Observation):
    workflow: Literal['WF08']
    topic: Literal['sales', 'billing', 'support', 'general']


class DueDate(Observation):
    workflow: Literal['WF09', 'WF12', 'WF14']
    days_remaining: int = Field(strict=True, ge=-36500, le=36500)
    completed: bool = Field(strict=True)


class Review(Observation):
    workflow: Literal['WF10', 'WF17', 'WF18', 'WF20']


class SupportTicket(Observation):
    workflow: Literal['WF11']
    impact: Literal['one_user', 'multiple_users', 'service_down']
    topic: Literal['access', 'billing', 'technical', 'general']


class SecurityIncident(Observation):
    workflow: Literal['WF16']
    severity: Literal['low', 'medium', 'high', 'critical']


Event = Annotated[
    Website | Deployment | Backup | ApplicationError | Infrastructure | Certificate
    | GitHubActivity | IncomingEmail | Enquiry | DueDate | Review | SupportTicket | SecurityIncident,
    Field(discriminator='workflow'),
]

DEADLINES = {
    'WF09': ('Sales follow-up', 1),
    'WF12': ('Project deadline', 7),
    'WF14': ('Subscription renewal', 30),
}
REVIEW_CHECKLISTS = {
    'WF10': ('Proposal preparation', ['Confirm requirements', 'Review pricing and scope', 'Approve draft for delivery']),
    'WF17': ('Employee onboarding', ['Confirm start date', 'Review access and equipment', 'Assign orientation owner']),
    'WF18': ('Customer onboarding', ['Confirm handoff', 'Assign implementation owner', 'Review kickoff prerequisites']),
    'WF20': ('Knowledge base update', ['Confirm content owner', 'Review visibility and changes', 'Approve publication']),
}


def classify(event):
    if isinstance(event, Website):
        failed = event.http_status is None or not 200 <= event.http_status < 400
        return 'Website availability', failed, 'Website check failed'
    if isinstance(event, Deployment):
        return 'Deployment failure notification', event.outcome == 'failure', 'Deployment failed'
    if isinstance(event, Backup):
        return 'Backup verification', event.outcome != 'verified', 'Backup verification failed'
    if isinstance(event, ApplicationError):
        return 'Application error monitoring', event.error_count >= event.window_minutes * 5, 'Application error rate exceeded'
    if isinstance(event, Infrastructure):
        return 'Infrastructure health', event.state != 'healthy', 'Infrastructure needs attention'
    if isinstance(event, Certificate):
        return 'TLS certificate expiry', event.days_remaining <= 30, 'TLS certificate expires within 30 days or is expired'
    if isinstance(event, GitHubActivity):
        return 'GitHub repository activity', event.commits + event.pull_requests > 0, 'New repository activity'
    if isinstance(event, IncomingEmail):
        import re
        words = set(re.findall(r'[a-z]+', event.subject.lower()))
        categories = {
            'security': {'phishing', 'security', 'compromise'},
            'support': {'outage', 'support', 'incident'},
            'finance': {'invoice', 'payment', 'billing'},
            'sales': {'proposal', 'quote', 'enquiry'},
        }
        category = next((name for name, terms in categories.items() if words & terms), 'general')
        return 'Incoming email classification', True, f'Email routed to {category}'
    if isinstance(event, Enquiry):
        return 'Customer enquiry routing', True, f'Enquiry routed to {event.topic}'
    if isinstance(event, DueDate):
        name, threshold = DEADLINES[event.workflow]
        return name, not event.completed and event.days_remaining <= threshold, f'{name} is due soon or overdue'
    if isinstance(event, SupportTicket):
        priority = {'one_user': 'normal', 'multiple_users': 'high', 'service_down': 'urgent'}[event.impact]
        return 'Support ticket classification', True, f'{priority.title()} ticket routed to {event.topic}'
    if isinstance(event, SecurityIncident):
        return 'Security incident notification', event.severity != 'low', f'{event.severity.title()} security incident'
    name, _ = REVIEW_CHECKLISTS[event.workflow]
    return name, True, f'{name} requires human review'


def ingest_identity(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    token = secret('JARVIS_OBSERVATION_WORKER_TOKEN')
    if len(token) < 32 or not token.isascii():
        raise HTTPException(503, 'Observation worker disabled')
    if not credentials or not credentials.credentials.isascii() or not hmac.compare_digest(
        credentials.credentials, token
    ):
        raise HTTPException(401, 'Invalid observation worker credentials')


def install(m):
    @m.app.post('/api/automation/observations', dependencies=[Depends(ingest_identity)])
    def observe(event: Event):
        try:
            limit = int(os.getenv('JARVIS_OBSERVATION_RATE_LIMIT', '600'))
            if not 1 <= limit <= 10000:
                raise ValueError
        except ValueError:
            raise HTTPException(503, 'Invalid observation rate limit')
        window = int(time.time()) // 60
        with m.db() as db:
            reserved = db.execute('''INSERT INTO observation_rate(window_id,requests) VALUES(?,1)
                ON CONFLICT(window_id) DO UPDATE SET requests=observation_rate.requests+1
                WHERE observation_rate.requests<?''', (window, limit))
            if reserved.rowcount != 1:
                raise HTTPException(429, 'Observation rate limit exceeded',
                                    headers={'Retry-After': str(60 - int(time.time()) % 60)})
            if window % 60 == 0:
                db.execute('DELETE FROM observation_rate WHERE window_id<?', (window - 1440,))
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
                'observation': event.model_dump(exclude={'subject'}),
                'notification': message if alert else None,
                'status': 'attention_required' if alert else 'recorded',
            }
            if isinstance(event, Review):
                _, checklist = REVIEW_CHECKLISTS[event.workflow]
                action = 'record.change'
                payload = json.dumps({
                    'workflow': event.workflow, 'event_id': event.event_id,
                    'record_reference': event.asset, 'checklist': checklist,
                }, sort_keys=True, separators=(',', ':'))
                approval = db.execute('''INSERT INTO approvals(actor,action,payload,payload_hash,status,created)
                    VALUES(NULL,?,?,?,?,?)''',
                    (action, payload, m.digest(action + '|' + payload), 'pending', m.now())).lastrowid
                result.update(approval_id=approval, status='pending_approval', checklist=checklist)
            created = db.execute('''INSERT INTO workflow_runs(workflow,actor,result,created)
                VALUES(?,NULL,?,?)''', (event.workflow, json.dumps(result), m.now()))
            run = created.lastrowid
            if alert:
                from workflow_delivery import enqueue
                enqueue(db, run)
            db.execute('UPDATE workflow_events SET run_id=? WHERE workflow=? AND event_id=?',
                       (run, event.workflow, event.event_id))
            m.audit(db, None, 'workflow.observation', {
                'principal': 'observation_worker', 'workflow': event.workflow,
                'run_id': run, 'status': result['status'], 'approval_id': result.get('approval_id'),
            })
        return {'run_id': run, 'status': result['status']}
