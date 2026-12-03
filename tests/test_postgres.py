"""Opt-in integration test against a disposable database, never production."""
import os
import secrets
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
        assert [r[0] for r in c.execute('SELECT version FROM schema_migrations ORDER BY version')]==[1,2,3,4,5,6,7,8,9,10,11,12,13,14,15]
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
    import agent_queue

    schema = 'jarvis_test_' + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as control:
        control.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
        try:
            monkeypatch.setenv('JARVIS_DATABASE_URL', make_conninfo(dsn, options=f'-c search_path={schema},public'))
            monkeypatch.setenv('JARVIS_VECTOR_ENABLED', '1')
            monkeypatch.setenv('JARVIS_EMBEDDINGS_ENABLED', '1')
            monkeypatch.setenv('OPENAI_EMBEDDING_MODEL', 'fixture')
            report_token = secrets.token_urlsafe(32)
            monkeypatch.setenv('JARVIS_REPORT_WORKER_TOKEN', report_token)
            monkeypatch.setenv('JARVIS_AUDIT_HMAC_KEY', secrets.token_urlsafe(32))
            monkeypatch.delenv('JARVIS_RAG_EXTERNAL_ENABLED', raising=False)
            marker = 'unique-terminal-passage'
            monkeypatch.setattr(vector_store, 'embeddings', lambda texts: [
                [1.0, 0.0] if marker in text else [0.0, 1.0] for text in texts
            ])
            email, password = 'admin@test.invalid', 'test-password-only'
            m.bootstrap(email, password)
            with TestClient(m.app) as client:
                login = client.post('/api/login', json={'email': email, 'password': password})
                assert login.status_code == 200
                client.headers['X-CSRF-Token'] = login.json()['csrf']
                body = 'Check the pressure valve. ' + 'é' * 7100 + marker
                document = client.post('/api/documents', json={
                    'title': 'Maintenance guide', 'body': body,
                })
                assert document.status_code == 200
                document_id = document.json()['id']
                with m.db() as db:
                    db.execute('''INSERT INTO document_vectors(document_id,model,content_hash,embedding)
                        VALUES(?,?,?,?::vector)''', (document_id, 'fixture',
                        vector_store.fingerprint({'title': 'Maintenance guide', 'body': body}), '[0,1]'))
                legacy = client.post('/api/knowledge/vector', json={'prompt': 'Maintenance'})
                assert legacy.json()[0]['start_offset'] == 0
                indexed = client.post('/api/knowledge/reindex', json={'ids': [document_id, document_id, 9999]})
                assert indexed.status_code == 200
                successful, missing = indexed.json()['results']
                assert successful['passages'] > 1
                assert missing == {'document_id': 9999, 'indexed': False, 'status': 404}
                rag = client.post('/api/intelligence/rag', json={'prompt': marker})
                assert rag.status_code == 200
                assert [source['id'] for source in rag.json()['sources']] == [document_id]
                source = rag.json()['sources'][0]
                assert source['start_offset'] > 6000
                assert source['excerpt'] == body[source['start_offset']:source['end_offset']]
                assert marker in rag.json()['answer']
                with m.db() as db:
                    db.execute("UPDATE documents SET visibility='admin' WHERE id=?", (document_id,))
                assert client.post('/api/knowledge/vector', json={'prompt': marker}).json() == []
                with m.db() as db:
                    db.execute("UPDATE documents SET visibility='staff' WHERE id=?", (document_id,))

                created = client.post('/api/conversations', json={'title': 'Maintenance'})
                assert created.status_code == 200
                path = f"/api/conversations/{created.json()['id']}"
                for prompt in ('Maintenance', 'Tell me more'):
                    turn = client.post(path + '/turns', json={'prompt': prompt})
                    assert turn.status_code == 200
                    assert turn.json()['sources'] == [document_id]
                assert len(client.get(path).json()) == 2
                assert client.put('/api/assistant/preferences', json={'mode': 'conversational'}).status_code == 200
                stream = client.post(path + '/stream', json={'prompt': 'Tell me more'})
                assert stream.status_code == 200
                assert 'authorised sources.' in stream.text
                assert client.delete(path).status_code == 200
                assert client.get(path).status_code == 404
                report_path = '/api/automation/reports/WF01'
                headers = {'Authorization': f'Bearer {report_token}'}
                report = client.post(report_path, headers=headers)
                assert report.status_code == 200
                assert client.post(report_path, headers=headers).json() == {
                    'run_id': report.json()['run_id'], 'status': 'already_available',
                }
                assert client.get('/api/audit?event=workflow.scheduled_report').status_code == 200
                assert client.get('/api/audit/integrity').json()['status'] == 'verified'
                profile = client.post('/api/agent-profiles', json={
                    'name': 'Fixture', 'department': 'operations',
                }).json()
                created = client.post(f"/api/agent-profiles/{profile['id']}/jobs", json={'prompt': 'Fixture'})
                assert created.status_code == 202
                now = int(agent_queue.time.time())
                job = agent_queue.claim(m, now)
                assert job['id'] == created.json()['id']
                assert agent_queue.finish(m, job, {'status': 'completed'}, now)
                monkeypatch.setenv('JARVIS_DESKTOP_ENABLED', '1')
                pending = client.post('/api/assistant/desktop', json={'action': 'calculator'})
                assert pending.status_code == 201
                target = f"/api/assistant/desktop/{pending.json()['id']}"
                claim = client.post(target + '/claim')
                assert claim.status_code == 200
                assert client.post(target + '/claim').status_code == 404
                assert client.post(target + '/result', json={
                    'claim': claim.json()['claim'], 'result': 'failed',
                }).status_code == 200
        finally:
            control.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))
