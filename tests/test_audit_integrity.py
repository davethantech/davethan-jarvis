import json
import secrets
import pytest

from audit_checkpoint import capture, verify_checkpoint, write_checkpoint
import audit_integrity

from test_app import clients, m


def test_signed_audit_search_redaction_and_tampering(clients, monkeypatch):
    admin, employee = clients
    monkeypatch.setenv('JARVIS_AUDIT_HMAC_KEY', secrets.token_urlsafe(32))
    with m.db() as db:
        assert audit_integrity.bootstrap_existing(db)['status'] == 'verified'
    created = admin.post('/api/records', json={
        'kind': 'projects', 'name': 'Fixture', 'status': 'open', 'notes': 'Private before',
    }).json()['id']
    assert admin.patch(f'/api/records/projects/{created}', json={
        'name': 'Fixture', 'status': 'done', 'notes': 'Private after',
    }).status_code == 200
    assert employee.get('/api/audit/integrity').status_code == 403
    [entry] = admin.get('/api/audit?event=record.updated').json()
    assert json.loads(entry['details'])['changed_fields'] == ['status', 'notes']
    assert 'Private' not in entry['details']
    assert admin.get(f"/api/audit?event=record.updated&before={entry['id']}").json() == []
    verified = admin.get('/api/audit/integrity').json()
    assert verified['status'] == 'verified'
    assert verified['verified_records'] == 4

    with m.db() as db:
        db.execute("UPDATE audit SET details='{}' WHERE id=?", (entry['id'],))
    assert admin.get('/api/audit/integrity').json() == {
        'status': 'mismatch', 'verified_records': 3, 'first_mismatch': entry['id'],
    }


def test_independent_checkpoint_refuses_overwrite_and_detects_rollback(clients, monkeypatch, tmp_path):
    _, _ = clients
    monkeypatch.setenv('JARVIS_AUDIT_HMAC_KEY', secrets.token_urlsafe(32))
    with m.db() as db:
        audit_integrity.bootstrap_existing(db)
        m.audit(db, None, 'fixture.initial')
        first = capture(db)
    with m.db() as db:
        m.audit(db, None, 'fixture.second')
        second = capture(db)
        assert verify_checkpoint(db, first)
    path = tmp_path / 'checkpoint.json'
    write_checkpoint(path, second)
    with pytest.raises(FileExistsError):
        write_checkpoint(path, first)
    with m.db() as db:
        db.execute('DELETE FROM audit_signatures WHERE audit_id=?', (second['head_id'],))
        db.execute('DELETE FROM audit WHERE id=?', (second['head_id'],))
        db.execute('UPDATE audit_chain SET head_id=?,head_mac=? WHERE singleton=1',
                   (first['head_id'], first['head_mac']))
        assert capture(db) == first
        assert not verify_checkpoint(db, json.loads(path.read_text(encoding='utf-8')))


def test_rotation_preserves_legacy_rows_and_checkpoints(clients, monkeypatch):
    old, new = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    monkeypatch.setenv('JARVIS_AUDIT_HMAC_KEY', old)
    with m.db() as db:
        audit_integrity.bootstrap_existing(db)
        m.audit(db, None, 'fixture.old')
        db.execute('UPDATE audit_signatures SET key_id=NULL')
        checkpoint = capture(db)
    monkeypatch.setenv('JARVIS_AUDIT_KEYRING_JSON', json.dumps([old, new]))
    with m.db() as db:
        audit_integrity.rotate(db, audit_integrity.key_id(new.encode()), m.now())
        m.audit(db, None, 'fixture.new')
        assert verify_checkpoint(db, checkpoint)
        assert capture(db)['head_id'] == checkpoint['head_id'] + 2
    monkeypatch.delenv('JARVIS_AUDIT_HMAC_KEY')
    monkeypatch.setenv('JARVIS_AUDIT_KEYRING_JSON', json.dumps([new]))
    with m.db() as db:
        assert audit_integrity.verify(db)['status'] == 'mismatch'
