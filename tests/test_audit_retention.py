from datetime import datetime, timedelta, timezone
import secrets
import subprocess

import pytest

import audit_retention
from test_app import clients, m


@pytest.mark.parametrize('mode', ['COMPLIANCE', 'GOVERNANCE'])
def test_immutable_checkpoint_requires_verified_compliance(tmp_path, monkeypatch, mode):
    calls = []
    checkpoint = tmp_path / 'head.json'
    checkpoint.write_text('{}', encoding='utf-8')

    def mocked(*arguments):
        calls.append(arguments)
        if arguments[0] == 'put-object':
            return {'VersionId': 'fixture-version'}
        return {'Retention': {'Mode': mode, 'RetainUntilDate':
                (datetime.now(timezone.utc) + timedelta(days=10)).isoformat()}}

    monkeypatch.setattr(audit_retention, 'aws', mocked)
    if mode == 'COMPLIANCE':
        assert audit_retention.publish(checkpoint, 'fixture-bucket', '012345678901', 'jarvis/staging', 7)['version'] == 'fixture-version'
    else:
        with pytest.raises(RuntimeError, match='required retention'):
            audit_retention.publish(checkpoint, 'fixture-bucket', '012345678901', 'jarvis/staging', 7)
    assert calls[0][calls[0].index('--if-none-match') + 1] == '*'
    assert calls[0][calls[0].index('--object-lock-mode') + 1] == 'COMPLIANCE'
    assert calls[1][-2:] == ('--version-id', 'fixture-version')


def test_signed_segments_link_at_cursor(clients, monkeypatch):
    monkeypatch.setenv('JARVIS_AUDIT_HMAC_KEY', secrets.token_urlsafe(32))
    with m.db() as db:
        import audit_integrity
        audit_integrity.bootstrap_existing(db)
        baseline = audit_integrity.verify(db)['head_id']
        m.audit(db, None, 'fixture.first')
        m.audit(db, None, 'fixture.second')
        first = audit_retention.capture_segment(db, baseline, 1)
        row = first['records'][0]
        assert row['event'] == 'fixture.first'
        second = audit_retention.capture_segment(db, row['id'], 1)
        assert second['previous_mac'] == row['mac']
        assert second['records'][0]['event'] == 'fixture.second'
        with pytest.raises(ValueError, match='not a signed audit record'):
            audit_retention.capture_segment(db, row['id'] + 100, 1)


@pytest.mark.parametrize('matches', [True, False])
def test_lost_storage_response_requires_exact_retained_version(tmp_path, monkeypatch, matches):
    artifact = tmp_path / 'fixture.json'
    artifact.write_text('{"fixture": true}', encoding='utf-8')
    original = {}

    def aws(*arguments):
        if arguments[0] == 'put-object':
            original['checksum'] = arguments[arguments.index('--checksum-sha256') + 1]
            original['until'] = arguments[arguments.index('--object-lock-retain-until-date') + 1]
            raise subprocess.CalledProcessError(1, 'synthetic upload')
        if arguments[0] == 'head-object':
            return {'ChecksumSHA256': original['checksum'] if matches else 'wrong',
                    'ServerSideEncryption': 'AES256', 'ObjectLockMode': 'COMPLIANCE',
                    'ObjectLockRetainUntilDate': original['until'], 'VersionId': 'fixture-version'}
        return {'Retention': {'Mode': 'COMPLIANCE', 'RetainUntilDate': original['until']}}

    monkeypatch.setattr(audit_retention, 'aws', aws)
    if matches:
        assert audit_retention.publish(artifact, 'fixture-bucket', '012345678901', 'test', 7)['version'] == 'fixture-version'
    else:
        with pytest.raises(RuntimeError, match='content could not be verified'):
            audit_retention.publish(artifact, 'fixture-bucket', '012345678901', 'test', 7)
