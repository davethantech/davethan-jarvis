"""Opt-in integration test against a disposable database, never production."""
import os
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pytest
import persistence as p

def test_postgres_migrations_and_insert(monkeypatch):
    dsn=os.getenv('JARVIS_TEST_POSTGRES_URL')
    if not dsn: pytest.skip('Disposable PostgreSQL DSN not supplied')
    monkeypatch.setenv('JARVIS_DATABASE_URL',dsn)
    with p.connect('unused') as c:
        p.migrate(c)
    with p.connect('unused') as c:
        p.migrate(c)
        assert [r[0] for r in c.execute('SELECT version FROM schema_migrations ORDER BY version')]==[1,2,3]
        row=c.execute("INSERT INTO documents(title,body,visibility,created) VALUES(?,?,?,?)",('example','sample','staff','test'))
        assert row.lastrowid
        c.execute("INSERT INTO document_vectors(document_id,model,content_hash,embedding) VALUES(?,?,?,?::vector)",(row.lastrowid,'test','hash','[1,0]'))
        assert c.execute('SELECT embedding <=> ?::vector AS distance FROM document_vectors WHERE document_id=?',('[1,0]',row.lastrowid)).fetchone()['distance']==0
        c.execute('DELETE FROM documents WHERE id=?',(row.lastrowid,))
