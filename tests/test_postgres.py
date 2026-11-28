"""Opt-in integration test against a disposable database, never production."""
import os
import sys
from pathlib import Path
from uuid import uuid4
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


def test_postgres_rag_and_conversation_routes(monkeypatch):
    dsn = os.getenv('JARVIS_TEST_POSTGRES_URL')
    if not dsn:
        pytest.skip('Disposable PostgreSQL DSN not supplied')

    import psycopg
    from psycopg import sql
    from psycopg.conninfo import make_conninfo
    from fastapi.testclient import TestClient
    import app as m
    import vector_store

    schema = 'jarvis_test_' + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as control:
        control.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
        try:
            monkeypatch.setenv('JARVIS_DATABASE_URL', make_conninfo(dsn, options=f'-c search_path={schema},public'))
            monkeypatch.setenv('JARVIS_VECTOR_ENABLED', '1')
            monkeypatch.setenv('JARVIS_EMBEDDINGS_ENABLED', '1')
            monkeypatch.setenv('OPENAI_EMBEDDING_MODEL', 'fixture')
            monkeypatch.delenv('JARVIS_RAG_EXTERNAL_ENABLED', raising=False)
            monkeypatch.setattr(vector_store, 'embeddings', lambda texts: [[1.0, 0.0] for _ in texts])
            email, password = 'admin@test.invalid', 'test-password-only'
            m.bootstrap(email, password)
            with TestClient(m.app) as client:
                login = client.post('/api/login', json={'email': email, 'password': password})
                assert login.status_code == 200
                client.headers['X-CSRF-Token'] = login.json()['csrf']
                document = client.post('/api/documents', json={
                    'title': 'Maintenance guide', 'body': 'Check the pressure valve.',
                })
                assert document.status_code == 200
                document_id = document.json()['id']
                assert client.post(f'/api/knowledge/index/{document_id}').status_code == 200
                rag = client.post('/api/intelligence/rag', json={'prompt': 'Maintenance'})
                assert rag.status_code == 200
                assert [source['id'] for source in rag.json()['sources']] == [document_id]

                created = client.post('/api/conversations', json={'title': 'Maintenance'})
                assert created.status_code == 200
                path = f"/api/conversations/{created.json()['id']}"
                for prompt in ('Maintenance', 'Tell me more'):
                    turn = client.post(path + '/turns', json={'prompt': prompt})
                    assert turn.status_code == 200
                    assert turn.json()['sources'] == [document_id]
                assert len(client.get(path).json()) == 2
                assert client.delete(path).status_code == 200
                assert client.get(path).status_code == 404
        finally:
            control.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))
