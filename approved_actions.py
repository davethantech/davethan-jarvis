"""Explicitly allowlisted local changes after independent human approval."""
import hmac
import json
from typing import Literal

from fastapi import Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

ACTION = 'record.status.change'
NOTICE = 'notification.relay'
RETRY_DELIVERY = 'workflow.delivery.retry'
N8N_WORKFLOW = 'n8n.workflow.change'


class StatusChange(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['applications', 'projects', 'incidents']
    record_id: int = Field(gt=0)
    expected_status: str = Field(max_length=100)
    new_status: str = Field(min_length=1, max_length=100)


class Notice(BaseModel):
    model_config = ConfigDict(extra='forbid')
    category: Literal['operations_review', 'security_review', 'staging_acceptance']


class RetryDelivery(BaseModel):
    model_config = ConfigDict(extra='forbid')
    run_id: int = Field(gt=0)


def lock_suffix(db):
    if getattr(db, 'dialect', '') == 'postgresql':
        return ' FOR UPDATE'
    db.execute('BEGIN IMMEDIATE')
    return ''


def install(m):
    from notification_relay import deliver

    @m.app.post('/api/approval-actions/record-status')
    def request_status_change(change: StatusChange, user=Depends(m.perm('manage'))):
        return request(change, ACTION, user)

    @m.app.post('/api/approval-actions/notification')
    def request_notice(notice: Notice, user=Depends(m.perm('manage'))):
        return request(notice, NOTICE, user)

    @m.app.post('/api/approval-actions/retry-delivery')
    def request_retry(delivery: RetryDelivery, user=Depends(m.perm('manage'))):
        with m.db() as db:
            found = db.execute("SELECT run_id FROM workflow_deliveries WHERE run_id=? AND state='failed'",
                               (delivery.run_id,)).fetchone()
        if not found:
            raise HTTPException(409, 'Only failed deliveries may be retried')
        return request(delivery, RETRY_DELIVERY, user)

    def request(payload, action, user):
        raw = json.dumps(payload.model_dump(), sort_keys=True, separators=(',', ':'))
        with m.db() as db:
            row = db.execute('''INSERT INTO approvals(actor,action,payload,payload_hash,status,created)
                VALUES(?,?,?,?,'pending',?)''',
                (user['id'], action, raw, m.digest(action + '|' + raw), m.now()))
            m.audit(db, user['id'], 'approval.requested', {'id': row.lastrowid, 'action': action})
        return {'id': row.lastrowid, 'status': 'pending'}

    def execute_n8n(approval_id, user):
        # Return a previously committed result without depending on current provider
        # availability. This preserves idempotent reads after an action has finished.
        with m.db() as lookup:
            lock = lock_suffix(lookup)
            existing = lookup.execute('SELECT * FROM approvals WHERE id=?' + lock,
                                      (approval_id,)).fetchone()
            if not existing:
                raise HTTPException(404, 'Approval not found')
            if existing['action'] != N8N_WORKFLOW:
                raise HTTPException(409, 'Approval action changed')
            if existing['actor'] == existing['reviewer'] or existing['reviewer'] is None:
                raise HTTPException(403, 'Independent approval required')
            people = {row['id']: row['role'] for row in lookup.execute('''SELECT id,role FROM users
                WHERE active=1 AND id IN (?,?,?) ORDER BY id''' + lock,
                (user['id'], existing['actor'], existing['reviewer']))}
            if ('manage' not in m.ROLES.get(people.get(user['id']), set())
                or 'manage' not in m.ROLES.get(people.get(existing['actor']), set())
                or 'approve' not in m.ROLES.get(people.get(existing['reviewer']), set())):
                raise HTTPException(403, 'Approval participants no longer have permission')
            raw = existing['payload']
            if not hmac.compare_digest(existing['payload_hash'], m.digest(N8N_WORKFLOW + '|' + raw)):
                raise HTTPException(409, 'Approved payload changed')
            saved = lookup.execute('SELECT result FROM approval_results WHERE approval_id=?',
                                   (approval_id,)).fetchone()
            if saved:
                return {'id': approval_id, 'status': 'executed',
                        'result': json.loads(saved['result']), 'repeated': True}
            if existing['status'] == 'executed':
                return {'id': approval_id, 'status': 'executed',
                        'result': None, 'repeated': True}

        # Fail closed until the production host, identity, data, audit, n8n and
        # operational acceptance gates have passed. This is checked immediately
        # before any new external workflow write.
        from deployment_readiness import require_governed_actions
        try:
            require_governed_actions(m)
        except RuntimeError as error:
            raise HTTPException(503, str(error)) from error

        # Commit an execution claim before making the external request. A timeout or
        # process crash must never cause an automatic second webhook invocation.
        with m.db() as db:
            lock = lock_suffix(db)
            approval = db.execute('SELECT * FROM approvals WHERE id=?' + lock, (approval_id,)).fetchone()
            if not approval:
                raise HTTPException(404, 'Approval not found')
            if approval['action'] != N8N_WORKFLOW:
                raise HTTPException(409, 'Approval action changed')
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
            if not hmac.compare_digest(approval['payload_hash'], m.digest(N8N_WORKFLOW + '|' + raw)):
                raise HTTPException(409, 'Approved payload changed')
            saved = db.execute('SELECT result FROM approval_results WHERE approval_id=?',
                               (approval_id,)).fetchone()
            if saved:
                result = json.loads(saved['result'])
                if approval['status'] == 'executing':
                    db.execute("UPDATE approvals SET status='executed' WHERE id=?", (approval_id,))
                return {'id': approval_id, 'status': 'executed', 'result': result, 'repeated': True}
            if approval['status'] == 'executed':
                return {'id': approval_id, 'status': 'executed', 'result': None, 'repeated': True}
            if approval['status'] != 'approved':
                raise HTTPException(409, 'Approval is not executable; reconcile any prior execution before retrying')
            claimed = db.execute("UPDATE approvals SET status='executing' WHERE id=? AND status='approved'",
                                 (approval_id,))
            if claimed.rowcount != 1:
                raise HTTPException(409, 'Approval is already being executed')
            m.audit(db, user['id'], 'approval.execution_started', {
                'id': approval_id, 'action': N8N_WORKFLOW,
                'requester': approval['actor'], 'reviewer': approval['reviewer'],
            })
        try:
            from n8n_lifecycle import perform_approved
            result = perform_approved(m, approval, user)
            with m.db() as db:
                db.execute("INSERT INTO approval_results(approval_id,result,created) VALUES(?,?,?)",
                           (approval_id, json.dumps(result, sort_keys=True), m.now()))
                m.audit(db, user['id'], 'n8n.workflow.' + result['operation'], {
                    'approval_id': approval_id, 'workflow_id': result['workflow_id'],
                    'requester': approval['actor'], 'reviewer': approval['reviewer'],
                })
                db.execute("UPDATE approvals SET status='executed' WHERE id=? AND status='executing'",
                           (approval_id,))
                m.audit(db, user['id'], 'approval.executed', {
                    'id': approval_id, 'action': N8N_WORKFLOW,
                    'requester': approval['actor'], 'reviewer': approval['reviewer'],
                })
            return {'id': approval_id, 'status': 'executed', 'result': result, 'repeated': False}
        except Exception as error:
            with m.db() as db:
                db.execute("UPDATE approvals SET status='failed' WHERE id=? AND status='executing'",
                           (approval_id,))
                m.audit(db, user['id'], 'approval.execution_failed', {
                    'id': approval_id, 'action': N8N_WORKFLOW,
                    'error_type': type(error).__name__,
                })
            raise

    @m.app.post('/api/approvals/{approval_id}/execute')
    def execute(approval_id: int, user=Depends(m.perm('manage'))):
        with m.db() as lookup:
            action_row = lookup.execute('SELECT action FROM approvals WHERE id=?',
                                        (approval_id,)).fetchone()
        if action_row and action_row['action'] == N8N_WORKFLOW:
            return execute_n8n(approval_id, user)
        with m.db() as db:
            lock = lock_suffix(db)
            approval = db.execute('SELECT * FROM approvals WHERE id=?' + lock, (approval_id,)).fetchone()
            if not approval:
                raise HTTPException(404, 'Approval not found')
            action = approval['action']
            if action not in {ACTION, NOTICE, RETRY_DELIVERY, N8N_WORKFLOW}:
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
            if not hmac.compare_digest(approval['payload_hash'], m.digest(action + '|' + raw)):
                raise HTTPException(409, 'Approved payload changed')
            if approval['status'] == 'executed':
                if action == N8N_WORKFLOW:
                    saved = db.execute('SELECT result FROM approval_results WHERE approval_id=?',
                                       (approval_id,)).fetchone()
                    return {'id': approval_id, 'status': 'executed',
                            'result': json.loads(saved['result']) if saved else None,
                            'repeated': True}
                return {'id': approval_id, 'status': 'executed', 'repeated': True}
            if action == RETRY_DELIVERY:
                try:
                    retry = RetryDelivery.model_validate_json(raw)
                except ValidationError:
                    raise HTTPException(409, 'Approved payload is invalid')
                reset = db.execute("""UPDATE workflow_deliveries SET state='queued',attempts=0,next_attempt=0
                    WHERE run_id=? AND state='failed'""", (retry.run_id,))
                if reset.rowcount != 1:
                    raise HTTPException(409, 'Delivery is no longer failed')
                db.execute("UPDATE approvals SET status='executed' WHERE id=?", (approval_id,))
                m.audit(db, user['id'], 'approval.executed', {'id': approval_id, 'action': action,
                        'run_id': retry.run_id, 'requester': approval['actor'], 'reviewer': approval['reviewer']})
                return {'id': approval_id, 'status': 'executed', 'repeated': False}
            if action == NOTICE:
                try:
                    notice = Notice.model_validate_json(raw)
                    deliver('approval', approval_id, notice.model_dump())
                except ValidationError:
                    raise HTTPException(409, 'Approved payload is invalid')
                except HTTPException as error:
                    m.audit(db, user['id'], 'approval.delivery_failed', {'id': approval_id, 'status': error.status_code})
                    return JSONResponse({'detail': error.detail}, status_code=error.status_code)
                db.execute("UPDATE approvals SET status='executed' WHERE id=?", (approval_id,))
                m.audit(db, user['id'], 'approval.executed', {'id': approval_id, 'action': action,
                        'requester': approval['actor'], 'reviewer': approval['reviewer']})
                return {'id': approval_id, 'status': 'executed', 'repeated': False}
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
