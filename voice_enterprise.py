"""Allowlisted application tools for an explicitly opted-in hosted voice lease."""
import json
import os
import time

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from typing import Literal

from agent_orchestration import TaskRequest
from hosted_voice import Close, settings, token_hash
from personal_assistant import DesktopRequest, desktop_enabled

MAX_CALLS = 12


class Arguments(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Search(Arguments):
    question: str = Field(min_length=1, max_length=500)


class AgentJob(Arguments):
    profile_id: int = Field(gt=0, le=2147483647)
    prompt: str = Field(min_length=1, max_length=500)


class JobStatus(Arguments):
    job_id: int = Field(gt=0, le=2147483647)


class Approval(Arguments):
    summary: str = Field(min_length=1, max_length=500)


class Desktop(Arguments):
    action: Literal['calculator', 'windows_settings', 'notepad', 'display_settings']


# One specification drives provider declarations, validation, and authorization.
TOOLS = {
    'search_knowledge': (Search, 'chat', False, 'Find staff knowledge passages and source IDs. Cite the returned IDs.'),
    'conversation_context': (Arguments, 'chat', False, 'Read recent context from the conversation explicitly selected in the browser.'),
    'executive_briefing': (Arguments, 'read', False, 'Read authorized executive briefing counts and snapshot time.'),
    'operations_status': (Arguments, 'manage', False, 'Read stored application statuses and infrastructure health.'),
    'workflow_status': (Arguments, 'manage', False, 'Read recent workflow run timestamps and delivery states.'),
    'approval_status': (Arguments, 'read', False, 'Read visible approval request IDs and statuses.'),
    'agent_catalog': (Arguments, 'manage', False, 'List departmental agent profile IDs and departments.'),
    'agent_status': (JobStatus, 'manage', False, 'Read the status and authorized result of your departmental agent job.'),
    'request_agent_job': (AgentJob, 'manage', True, 'Prepare a departmental agent job for explicit on-screen confirmation.'),
    'request_approval': (Approval, 'read', True, 'Prepare a record-change approval request for explicit on-screen confirmation.'),
    'request_desktop': (Desktop, 'chat', True, 'Prepare an allowlisted Windows action for on-screen and separate local confirmation.'),
}


def enabled():
    return os.getenv('JARVIS_VOICE_ENTERPRISE_ENABLED') == '1'


def declarations(permissions):
    definitions = []
    for name, (schema, permission, _, description) in TOOLS.items():
        if permission not in permissions:
            continue
        if name == 'request_desktop' and os.getenv('JARVIS_DESKTOP_ENABLED') != '1':
            continue
        parameters = schema.model_json_schema()
        parameters.pop('title', None)
        definitions.append({'type': 'function', 'name': name, 'description': description,
                            'parameters': parameters})
    return definitions


class Event(Close):
    call_id: str = Field(min_length=1, max_length=96, pattern=r'^[A-Za-z0-9_-]+$')


class Invocation(Event):
    name: str = Field(max_length=50)
    arguments: str = Field(max_length=2500)


def authorized_lease(m, db, user, hashed):
    row = db.execute("""UPDATE voice_leases SET expires=expires WHERE token=? AND owner=?
        AND enterprise_session=? AND state='active' AND expires>? RETURNING conversation_id""",
        (hashed, user['id'], token_hash(user['csrf']), time.time())).fetchone()
    if not row:
        raise HTTPException(403, 'An active consented voice session is required')
    return row


def authorize(m, tool, user):
    if tool not in TOOLS or TOOLS[tool][1] not in m.ROLES.get(user['role'], ()):
        raise HTTPException(403, 'Voice tool is unavailable for this role')
    if tool == 'request_desktop':
        desktop_enabled()


def read_tool(m, name, args, user, conversation):
    services = m.voice_services
    if name == 'search_knowledge':
        return services['knowledge'](args.question, user)
    if name == 'conversation_context':
        return services['context'](conversation, user) if conversation else []
    if name == 'executive_briefing':
        return services['briefing'](user)
    if name == 'operations_status':
        health = services['health'](user)
        with m.db() as db:
            rows = db.execute("""SELECT status,count(*) n FROM records WHERE kind='applications'
                GROUP BY status ORDER BY n DESC LIMIT 12""")
            return {'applications': [dict(row) for row in rows], 'health': health}
    if name == 'workflow_status':
        with m.db() as db:
            return [dict(row) for row in db.execute("""SELECT r.id,r.workflow,r.created,d.state AS delivery
                FROM workflow_runs r LEFT JOIN workflow_deliveries d ON d.run_id=r.id
                ORDER BY r.id DESC LIMIT 10""")]
    if name == 'approval_status':
        return [{k: row[k] for k in ('id', 'action', 'status')} for row in m.approvals(user)[:10]]
    if name == 'agent_catalog':
        return [{k: row[k] for k in ('id', 'name', 'department')} for row in services['agents'](user)[:12]]
    if name == 'agent_status':
        return services['agent_status'](args.job_id, user)
    raise HTTPException(400, 'Unknown read tool')


def apply(m, name, args, user):
    if name == 'request_agent_job':
        return m.voice_services['agent_queue'](args.profile_id, TaskRequest(prompt=args.prompt), user)
    if name == 'request_approval':
        return m.request_action(m.Action(action='record.change', payload={'summary': args.summary}), user)
    if name == 'request_desktop':
        return m.voice_services['desktop'](DesktopRequest(action=args.action), user)
    raise HTTPException(400, 'Unknown action')


def install(m):
    @m.app.post('/api/assistant/hosted-voice/tool')
    def invoke(body: Invocation, user=Depends(m.perm('chat'))):
        if not enabled() or not settings():
            raise HTTPException(503, 'Enterprise voice is disabled')
        authorize(m, body.name, user)
        schema, _, confirmation, _ = TOOLS[body.name]
        try:
            args = schema.model_validate_json(body.arguments)
        except ValidationError:
            raise HTTPException(422, 'Invalid voice tool arguments') from None
        hashed = token_hash(body.grant)
        with m.db() as db:
            lease = authorized_lease(m, db, user, hashed)
            count = db.execute('SELECT count(*) FROM voice_tool_calls WHERE lease=?', (hashed,)).fetchone()[0]
            if count >= MAX_CALLS:
                raise HTTPException(429, 'Voice tool allowance exhausted')
            status = 'pending' if confirmation else 'read'
            fresh = db.execute("""INSERT INTO voice_tool_calls(lease,call_id,name,status,arguments)
                VALUES(?,?,?,?,?) ON CONFLICT(lease,call_id) DO NOTHING""",
                (hashed, body.call_id, body.name, status, args.model_dump_json() if confirmation else None))
            if not fresh.rowcount:
                raise HTTPException(409, 'Voice tool call was already handled')
            m.audit(db, user['id'], 'assistant.voice.tool', {'name': body.name, 'status': status})
        if confirmation:
            return {'status': 'confirmation_required', 'review': {'name': body.name, 'details': args.model_dump()}}
        output = read_tool(m, body.name, args, user, lease['conversation_id'])
        serialized = json.dumps(output, ensure_ascii=False, default=str)
        if len(serialized.encode()) > 14000:
            return {'status': 'too_large', 'message': 'Narrow the request or open the corresponding dashboard.'}
        return {'status': 'ok', 'data': output}

    @m.app.post('/api/assistant/hosted-voice/dismiss', status_code=204)
    def dismiss(body: Event, user=Depends(m.perm('chat'))):
        hashed = token_hash(body.grant)
        with m.db() as db:
            authorized_lease(m, db, user, hashed)
            result = db.execute("""UPDATE voice_tool_calls SET status='dismissed',arguments=NULL
                WHERE lease=? AND call_id=? AND status='pending'""", (hashed, body.call_id))
            if result.rowcount:
                m.audit(db, user['id'], 'assistant.voice.dismissed')

    @m.app.post('/api/assistant/hosted-voice/confirm')
    def confirm(body: Event, user=Depends(m.perm('chat'))):
        if not enabled() or not settings():
            raise HTTPException(503, 'Enterprise voice is disabled')
        hashed = token_hash(body.grant)
        with m.db() as db:
            authorized_lease(m, db, user, hashed)
            proposal = db.execute("""SELECT name,arguments FROM voice_tool_calls
                WHERE lease=? AND call_id=? AND status='pending'""", (hashed, body.call_id)).fetchone()
            if not proposal:
                raise HTTPException(409, 'No pending voice confirmation')
            authorize(m, proposal['name'], user)
            args = TOOLS[proposal['name']][0].model_validate_json(proposal['arguments'])
            db.execute("""UPDATE voice_tool_calls SET status='consumed',arguments=NULL
                WHERE lease=? AND call_id=?""", (hashed, body.call_id))
            m.audit(db, user['id'], 'assistant.voice.confirmed', {'name': proposal['name']})
        return apply(m, proposal['name'], args, user)
