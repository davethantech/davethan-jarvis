import json
import secrets
import pytest

from audit_checkpoint import capture, verify_checkpoint, write_checkpoint

from test_app import clients, m


def test_signed_audit_search_redaction_and_tampering(clients, monkeypatch):
    admin, employee = clients
    monkeypatch.setenv('JARVIS_AUDIT_HMAC_KEY', secrets.token_urlsafe(32))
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
    assert verified['verified_records'] == 2

    with m.db() as db:
        db.execute("UPDATE audit SET details='{}' WHERE id=?", (entry['id'],))
    assert admin.get('/api/audit/integrity').json() == {
        'status': 'mismatch', 'verified_records': 1, 'first_mismatch': entry['id'],
    }


def test_independent_checkpoint_refuses_overwrite_and_detects_rollback(clients, monkeypatch, tmp_path):
    _, _ = clients
    monkeypatch.setenv('JARVIS_AUDIT_HMAC_KEY', secrets.token_urlsafe(32))
    with m.db() as db:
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
