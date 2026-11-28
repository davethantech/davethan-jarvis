"""Explicitly allowlisted local changes after independent human approval."""
import hmac
import json
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

ACTION = 'record.status.change'


class StatusChange(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['applications', 'projects', 'incidents']
    record_id: int = Field(gt=0)
    expected_status: str = Field(max_length=100)
    new_status: str = Field(min_length=1, max_length=100)


def lock_suffix(db):
    if getattr(db, 'dialect', '') == 'postgresql':
        return ' FOR UPDATE'
    db.execute('BEGIN IMMEDIATE')
    return ''


def install(m):
    @m.app.post('/api/approval-actions/record-status')
    def request_status_change(change: StatusChange, user=Depends(m.perm('manage'))):
        raw = json.dumps(change.model_dump(), sort_keys=True, separators=(',', ':'))
        with m.db() as db:
            row = db.execute('''INSERT INTO approvals(actor,action,payload,payload_hash,status,created)
                VALUES(?,?,?,?,'pending',?)''',
                (user['id'], ACTION, raw, m.digest(ACTION + '|' + raw), m.now()))
            m.audit(db, user['id'], 'approval.requested', {'id': row.lastrowid, 'action': ACTION})
        return {'id': row.lastrowid, 'status': 'pending'}

    @m.app.post('/api/approvals/{approval_id}/execute')
    def execute(approval_id: int, user=Depends(m.perm('manage'))):
        with m.db() as db:
            lock = lock_suffix(db)
            approval = db.execute('SELECT * FROM approvals WHERE id=?' + lock, (approval_id,)).fetchone()
            if not approval:
                raise HTTPException(404, 'Approval not found')
            if approval['action'] != ACTION:
                raise HTTPException(409, 'This action has no execution adapter')
            if approval['status'] not in {'approved', 'executed'}:
                raise HTTPException(409, 'Independent approval required')
            if approval['actor'] == approval['reviewer'] or approval['reviewer'] is None:
                raise HTTPException(403, 'Independent approval required')
            people = {row['id']: row['role'] for row in db.execute('''SELECT id,role FROM users
                WHERE active=1 AND id IN (?,?,?) ORDER BY id''' + lock,
                (user['id'], approval['actor'], approval['reviewer']))}
            if ('manage' not in m.ROLES.get(people.get(user['id']), set())
                or 'manage' not in m.ROLES.get(people.get(approval['actor']), set())
                or 'approve' not in m.ROLES.get(people.get(approval['reviewer']), set())):
                raise HTTPException(403, 'Approval participants no longer have permission')
            raw = approval['payload']
            if not hmac.compare_digest(approval['payload_hash'], m.digest(ACTION + '|' + raw)):
                raise HTTPException(409, 'Approved payload changed')
            if approval['status'] == 'executed':
                return {'id': approval_id, 'status': 'executed', 'repeated': True}
            try:
                change = StatusChange.model_validate_json(raw)
            except ValidationError:
                raise HTTPException(409, 'Approved payload is invalid')
            updated = db.execute('UPDATE records SET status=? WHERE id=? AND kind=? AND status=?',
                                 (change.new_status, change.record_id, change.kind, change.expected_status))
            if updated.rowcount != 1:
                raise HTTPException(409, 'Record missing or status changed since approval')
            db.execute("UPDATE approvals SET status='executed' WHERE id=?", (approval_id,))
            m.audit(db, user['id'], 'approval.executed', {
                'id': approval_id, 'action': ACTION, 'record_id': change.record_id,
                'kind': change.kind, 'requester': approval['actor'], 'reviewer': approval['reviewer'],
            })
        return {'id': approval_id, 'status': 'executed', 'repeated': False}
