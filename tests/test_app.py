import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import app as m
from fastapi.testclient import TestClient
import pytest
@pytest.fixture
def clients(tmp_path,monkeypatch):
    monkeypatch.setattr(m,'DB',str(tmp_path/'test.db')); m.bootstrap('admin@test.invalid','very-long-test-password');m.bootstrap('employee@test.invalid','very-long-test-password','employee')
    a=TestClient(m.app);e=TestClient(m.app)
    for client,email in [(a,'admin@test.invalid'),(e,'employee@test.invalid')]:
        r=client.post('/api/login',json={'email':email,'password':'very-long-test-password'});assert r.status_code==200;client.headers['X-CSRF-Token']=r.json()['csrf']
    return a,e

def test_health(clients): assert clients[0].get('/api/health').json()['production_actions'] is False

def test_dashboard_reports_configured_but_unverified_integrations(clients, monkeypatch):
    admin, _ = clients
    monkeypatch.setenv('JARVIS_N8N_ENABLED', '1')
    monkeypatch.setenv('N8N_API_KEY', 'fixture-only')
    monkeypatch.setenv('JARVIS_N8N_URL', 'https://n8n.example.test')
    monkeypatch.setenv('JARVIS_GITHUB_ACTIVITY_ENABLED', '1')
    monkeypatch.setenv('JARVIS_GITHUB_ACTIVITY_REPO', 'davethantech/davethan-jarvis')
    dashboard = admin.get('/api/dashboard').json()
    assert dashboard['integrations']['n8n'] == 'configured; connection not verified'
    assert dashboard['integrations']['GitHub'] == 'configured; connection not verified'
    assert dashboard['integrations']['Google Workspace'] == 'not enabled'
    assert dashboard['integrations']['production monitoring'] == 'not implemented'
    assert dashboard['production_actions'] is False

def test_no_public_registration(clients): assert clients[0].post('/api/register',json={}).status_code==404
def test_rbac(clients):
    a,e=clients;assert e.get('/api/audit').status_code==403;assert e.get('/api/records/hr').status_code==403;assert e.post('/api/records',json={'kind':'projects','name':'X','status':'test'}).status_code==403
    assert a.post('/api/records',json={'kind':'projects','name':'X','status':'test'}).status_code==200;assert e.get('/api/records/projects').json()[0]['name']=='X'
def test_csrf(clients):
    a,e=clients;assert a.post('/api/records',headers={'X-CSRF-Token':'bad'},json={'kind':'projects','name':'X','status':'test'}).status_code==403
def test_knowledge_acl(clients):
    a,e=clients;assert a.post('/api/documents',json={'title':'Private document','body':'Secret marker','visibility':'admin'}).status_code==200
    assert e.get('/api/knowledge?q=marker').json()==[];assert len(a.get('/api/knowledge?q=marker').json())==1
    assert e.post('/api/chat',json={'prompt':'marker'}).json()['sources']==[]
def test_approval(clients):
    a,e=clients;r=e.post('/api/approvals',json={'action':'email.send','payload':{'to':'test.invalid'}});i=r.json()['id'];h=a.get('/api/approvals').json()[0]['payload_hash'];assert a.post(f'/api/approvals/{i}/decision',json={'decision':'approved','payload_hash':'bad'}).status_code==409
    assert e.post(f'/api/approvals/{i}/decision',json={'decision':'approved','payload_hash':h}).status_code==403
    assert a.post(f'/api/approvals/{i}/decision',json={'decision':'approved','payload_hash':h}).json()['executed'] is False
    assert a.post(f'/api/approvals/{i}/decision',json={'decision':'approved','payload_hash':h}).status_code==409
def test_logout(clients):
    a,e=clients;assert e.post('/api/logout').status_code==200;assert e.get('/api/me').status_code==401
def test_invalid_login_throttle(clients):
    c=TestClient(m.app)
    for _ in range(5): assert c.post('/api/login',json={'email':'unknown@test.invalid','password':'bad'}).status_code==401
    assert c.post('/api/login',json={'email':'unknown@test.invalid','password':'bad'}).status_code==429
def test_unknown_action(clients): assert clients[0].post('/api/approvals',json={'action':'delete.server','payload':{}}).status_code==400

def test_non_ascii_security_tokens_are_rejected(clients):
    admin, employee = clients
    response = admin.post('/api/logout', headers={'X-CSRF-Token': b'\xe9'})
    assert response.status_code == 403
    approval = employee.post('/api/approvals', json={'action': 'record.change', 'payload': {}})
    approval_id = approval.json()['id']
    response = admin.post(f'/api/approvals/{approval_id}/decision', json={
        'decision': 'approved', 'payload_hash': 'é',
    })
    assert response.status_code == 409

def test_concurrent_login_throttle(clients):
    def fail_login(_):
        with TestClient(m.app) as client:
            return client.post('/api/login', json={
                'email': 'unknown@test.invalid', 'password': 'bad',
            }).status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(fail_login, range(8)))
    assert sorted(statuses) == [401] * 5 + [429] * 3

def test_public_network_disabled(clients,monkeypatch):
    monkeypatch.delenv('JARVIS_PUBLIC_READ_ENABLED',raising=False)
    a,e=clients
    assert a.get('/api/github/public').status_code==503
    assert a.get('/api/monitor/public').status_code==503
    assert e.get('/api/github/public').status_code==403


def test_local_password_login_can_be_disabled_for_sso_only_production(monkeypatch):
    monkeypatch.setenv('JARVIS_LOCAL_LOGIN_ENABLED', '0')
    response = TestClient(m.app).post('/api/login', json={
        'email': 'admin@test.invalid', 'password': 'very-long-test-password',
    })
    assert response.status_code == 403
    assert 'Google Workspace' in response.json()['detail']


def test_production_readiness_endpoint_is_admin_only(clients, monkeypatch):
    admin, employee = clients
    import integrations
    monkeypatch.setattr(integrations, 'n8n_status', lambda: [])
    assert employee.get('/api/operations/readiness').status_code == 403
    response = admin.get('/api/operations/readiness')
    assert response.status_code == 200
    body = response.json()
    assert body['status'] == 'blocked'
    assert body['production_actions'] is False
    assert body['unrestricted_actions_supported'] is False
    assert 'n8n_connection' in body
