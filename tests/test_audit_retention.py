from datetime import datetime, timedelta, timezone

import pytest

import audit_retention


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
