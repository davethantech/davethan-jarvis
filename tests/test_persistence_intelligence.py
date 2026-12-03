import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app as m
from fastapi.testclient import TestClient
import pytest

@pytest.fixture
def users(tmp_path,monkeypatch):
    monkeypatch.delenv('JARVIS_DATABASE_URL',raising=False)
    monkeypatch.delenv('JARVIS_RAG_EXTERNAL_ENABLED',raising=False)
    monkeypatch.setattr(m,'DB',str(tmp_path/'db.sqlite'))
    m.bootstrap('a@test.invalid','very-long-test-password')
    m.bootstrap('e@test.invalid','very-long-test-password','employee')
    clients=[]
    for address in ('a@test.invalid','e@test.invalid'):
        c=TestClient(m.app)
        r=c.post('/api/login',json={'email':address,'password':'very-long-test-password'})
        assert r.status_code==200
        c.headers['X-CSRF-Token']=r.json()['csrf']
        clients.append(c)
    return clients

def test_migrations_repeatable(users):
    m.init()
    with m.db() as c:
        assert [r[0] for r in c.execute('SELECT version FROM schema_migrations ORDER BY version')]==[1,2,3,4,5,6,7,8,9,10,11,12,13,14,15]

def test_rag_access(users):
    a,e=users
    assert a.post('/api/documents',json={'title':'Restricted orchid','body':'orchid confidential','visibility':'admin'}).status_code==200
    assert a.post('/api/documents',json={'title':'Staff orchid','body':'orchid public','visibility':'staff'}).status_code==200
    r=e.post('/api/intelligence/rag',json={'prompt':'orchid'})
    assert r.status_code==200
    assert [s['title'] for s in r.json()['sources']]==['Staff orchid']
    assert 'confidential' not in r.json()['answer']

def test_agent_read_only(users):
    a,e=users
    r=a.post('/api/agent-profiles',json={'name':'Ops','department':'operations'})
    assert r.status_code==200
    pid=r.json()['id']
    assert e.post(f'/api/agent-profiles/{pid}/run').status_code==403
    assert a.post('/api/records',json={'kind':'applications','name':'Example','status':'ready'}).status_code==200
    r=a.post(f'/api/agent-profiles/{pid}/run')
    assert r.status_code==200 and r.json()['external_actions'] is False
    assert r.json()['counts']['applications']=={'ready':1}
    assert len(a.get('/api/agent-runs').json())==1
