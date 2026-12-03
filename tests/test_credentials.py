import pytest

from credentials import secret
from persistence import connect


def test_systemd_file_precedes_local_environment(tmp_path, monkeypatch):
    monkeypatch.setenv('CREDENTIALS_DIRECTORY', str(tmp_path))
    monkeypatch.setenv('JARVIS_DATABASE_URL', 'local-fixture')
    assert secret('JARVIS_DATABASE_URL') == 'local-fixture'
    credential = tmp_path / 'JARVIS_DATABASE_URL'
    credential.write_text('managed-fixture\n', encoding='utf-8')
    assert secret('JARVIS_DATABASE_URL') == 'managed-fixture'
    credential.write_text('', encoding='utf-8')
    with pytest.raises(RuntimeError, match='Invalid service credential'):
        secret('JARVIS_DATABASE_URL')


def test_staging_refuses_fallback_to_sqlite(tmp_path, monkeypatch):
    monkeypatch.setenv('JARVIS_REQUIRE_POSTGRES', '1')
    monkeypatch.delenv('CREDENTIALS_DIRECTORY', raising=False)
    monkeypatch.delenv('JARVIS_DATABASE_URL', raising=False)
    db = tmp_path / 'fallback.db'
    with pytest.raises(RuntimeError, match='PostgreSQL is required'):
        with connect(db):
            pass
    assert not db.exists()
