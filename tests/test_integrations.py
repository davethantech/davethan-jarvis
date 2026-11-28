from test_app import clients
import integrations as i
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi.testclient import TestClient
from app import app

def test_disabled(clients,monkeypatch):
 a,e=clients
 for k in ('JARVIS_MAIL_ENABLED','JARVIS_N8N_ENABLED','JARVIS_GOOGLE_ENABLED','JARVIS_EMBEDDINGS_ENABLED'):monkeypatch.delenv(k,raising=False)
 assert a.get('/api/mail/preview').status_code==503
 assert a.get('/api/n8n/workflows').status_code==503
 assert a.get('/api/auth/google/start').status_code==503
 assert a.post('/api/knowledge/semantic',json={'prompt':'test'}).status_code==503
 assert e.get('/api/mail/preview').status_code==403

def test_semantic_acl(clients,monkeypatch):
 a,e=clients;monkeypatch.setenv('JARVIS_EMBEDDINGS_ENABLED','1');seen=[]
 def embed(texts):seen.extend(texts);return [[1.,0.] for _ in texts]
 monkeypatch.setattr(i,'embeddings',embed)
 for vis,body in [('staff','public handbook'),('admin','PRIVATE SECRET')]:a.post('/api/documents',json={'title':vis,'body':body,'visibility':vis})
 assert len(e.post('/api/knowledge/semantic',json={'prompt':'guide'}).json())==1
 assert len(a.post('/api/knowledge/semantic',json={'prompt':'guide'}).json())==1
 assert not any('PRIVATE SECRET' in x for x in seen)

def test_oidc_state(clients,monkeypatch):
 a,e=clients
 for k,v in {'JARVIS_GOOGLE_ENABLED':'1','GOOGLE_CLIENT_ID':'test','GOOGLE_CLIENT_SECRET':'test','GOOGLE_REDIRECT_URI':'https://example.invalid/callback','GOOGLE_ALLOWED_DOMAIN':'example.invalid'}.items():monkeypatch.setenv(k,v)
 r=a.get('/api/auth/google/start',follow_redirects=False);assert r.status_code==307;assert 'code_challenge_method=S256' in r.headers['location'];assert 'Secure' in r.headers['set-cookie']
 assert a.get('/api/auth/google/callback?code=x&state=wrong').status_code==400

def test_n8n_read(clients,monkeypatch):
 a,e=clients;monkeypatch.setattr(i,'n8n_status',lambda:[{'id':'1','name':'Test','active':False}]);assert a.get('/api/n8n/workflows').json()[0]['active'] is False;assert e.get('/api/n8n/workflows').status_code==403


def test_oidc_callback_consumes_state_and_rejects_subject_conflicts(clients, monkeypatch):
    for key, value in {
        'JARVIS_GOOGLE_ENABLED': '1',
        'GOOGLE_CLIENT_ID': 'fixture',
        'GOOGLE_CLIENT_SECRET': 'fixture',
        'GOOGLE_REDIRECT_URI': 'https://testserver/api/auth/google/callback',
        'GOOGLE_ALLOWED_DOMAIN': 'test.invalid',
    }.items():
        monkeypatch.setenv(key, value)
    exchanges = []

    def exchange(url, **kwargs):
        exchanges.append(kwargs['data'])
        return httpx.Response(200, json={'id_token': 'fixture'}, request=httpx.Request('POST', url))

    identity = {'email': 'employee@test.invalid', 'sub': 'fixture-subject'}
    monkeypatch.setattr(i.httpx, 'post', exchange)
    monkeypatch.setattr(i, 'google_claims', lambda *args: identity)

    def start(client):
        response = client.get('/api/auth/google/start')
        assert response.status_code == 307
        return parse_qs(urlsplit(response.headers['location']).query)['state'][0]

    with TestClient(app, base_url='https://testserver', follow_redirects=False) as client:
        state = start(client)
        path = '/api/auth/google/callback'
        callback = client.get(path, params={'code': 'fixture', 'state': state})
        assert callback.status_code == 307
        assert 'Secure' in callback.headers['set-cookie']
        assert client.get('/api/me').json()['role'] == 'employee'
        replay = client.get(path, params={'code': 'fixture', 'state': state},
                            headers={'Cookie': f'jarvis_oidc={state}'})
        assert replay.status_code == 400
        assert len(exchanges) == 1
        assert exchanges[0]['code_verifier']

        identity['email'] = 'admin@test.invalid'
        state = start(client)
        assert client.get(path, params={'code': 'fixture', 'state': state}).status_code == 403
        identity.update(email='employee@test.invalid', sub='different-subject')
        state = start(client)
        assert client.get(path, params={'code': 'fixture', 'state': state}).status_code == 403
