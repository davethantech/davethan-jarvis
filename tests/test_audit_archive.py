import secrets

import pytest

import audit_archive
from test_app import clients, m


def test_scheduled_archive_resumes_same_segment_after_lost_response(clients, monkeypatch, tmp_path):
    monkeypatch.setenv('JARVIS_AUDIT_HMAC_KEY', secrets.token_urlsafe(32))
    with m.db() as db:
        import audit_integrity
        audit_integrity.bootstrap_existing(db)
        baseline = audit_integrity.verify(db)['head_id']
        m.audit(db, None, 'fixture.first')
    audit_archive.write(tmp_path / 'cursor.json', {'id': baseline})
    calls = []

    def send(path, bucket, owner, prefix, days, *, object_name):
        calls.append((object_name, path.read_bytes()))
        if len(calls) == 1:
            raise TimeoutError('fixture')
        return {'bucket': bucket, 'key': prefix + '/' + object_name,
                'version': 'fixture', 'retain_until': '2099-01-01T00:00:00+00:00'}

    monkeypatch.setattr(audit_archive, 'publish', send)
    monkeypatch.setattr(audit_archive, 'verify_retention', lambda *args: None)
    arguments = (m, tmp_path, 'fixture-bucket', '012345678901', 'test', 3)
    with pytest.raises(TimeoutError):
        audit_archive.archive_once(*arguments)
    with m.db() as db:
        m.audit(db, None, 'fixture.second')
    assert audit_archive.archive_once(*arguments)
    assert calls[0] == calls[1]
    assert audit_archive.archive_once(*arguments)
    assert not audit_archive.archive_once(*arguments)
    assert calls[2][0] != calls[1][0]
