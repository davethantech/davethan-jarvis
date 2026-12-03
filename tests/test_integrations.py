from test_app import clients
import integrations as i
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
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

def test_integrations_status_verifies_live_n8n_connection(clients, monkeypatch):
    admin, _ = clients
    monkeypatch.setenv('JARVIS_N8N_ENABLED', '1')
    monkeypatch.setattr(i, 'n8n_status', lambda: [
        {'id': 'flow-1', 'name': 'JARVIS smoke workflow', 'active': False},
    ])
    response = admin.get('/api/integrations')
    assert response.status_code == 200
    assert response.json()['n8n'] == {
        'enabled': True, 'verified': True, 'status': 'connected', 'workflow_count': 1,
    }


def test_integrations_status_reports_n8n_unavailable_without_leaking_error(clients, monkeypatch):
    from fastapi import HTTPException
    admin, _ = clients
    monkeypatch.setenv('JARVIS_N8N_ENABLED', '1')

    def unavailable():
        raise HTTPException(503, 'n8n API key is missing')

    monkeypatch.setattr(i, 'n8n_status', unavailable)
    response = admin.get('/api/integrations')
    assert response.status_code == 200
    assert response.json()['n8n'] == {
        'enabled': True, 'verified': False, 'status': 'unavailable',
    }


def test_mail_adapter_reads_headers_without_mutating_messages(clients, monkeypatch):
    admin, employee = clients
    monkeypatch.setenv('JARVIS_MAIL_ENABLED', '1')
    monkeypatch.setenv('MAIL_USERNAME', 'mailbox@test.invalid')
    monkeypatch.setenv('MAIL_PASSWORD', 'fixture')
    calls = []

    class DisposableMailbox:
        def __init__(self, host, port, *, ssl_context, timeout):
            assert (host, port, timeout) == ('imap.hostinger.com', 993, 15)
            assert ssl_context.check_hostname

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def login(self, user, password):
            assert (user, password) == ('mailbox@test.invalid', 'fixture')

        def select(self, label, *, readonly):
            assert label == 'INBOX' and readonly
            return 'OK', []

        def uid(self, *args):
            calls.append(args)
            if args[0] == 'search':
                return 'OK', [b'1']
            assert args[2] == '(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])'
            return 'OK', [(b'1', b'From: user@test.invalid\r\nSubject: Fixture invoice\r\n\r\n')]

    monkeypatch.setattr(i.imaplib, 'IMAP4_SSL', DisposableMailbox)
    assert employee.get('/api/mail/preview').status_code == 403
    response = admin.get('/api/mail/preview')
    assert response.status_code == 200
    assert response.json()[0]['category'] == 'finance'
    assert [call[0] for call in calls] == ['search', 'fetch']


def test_oidc_callback_consumes_state_and_rejects_subject_conflicts(clients, monkeypatch, tmp_path):
    for key, value in {
        'JARVIS_GOOGLE_ENABLED': '1',
        'GOOGLE_CLIENT_ID': 'fixture',
        'GOOGLE_CLIENT_SECRET': 'fixture',
        'GOOGLE_REDIRECT_URI': 'https://testserver/api/auth/google/callback',
        'GOOGLE_ALLOWED_DOMAIN': 'test.invalid',
        'JARVIS_REQUIRE_GOOGLE_SSO': '1',
        'JARVIS_GOOGLE_SSO_STATUS_FILE': str(tmp_path / 'google-sso-status.json'),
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
        assert (tmp_path / 'google-sso-status.json').is_file()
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


def test_google_claim_validation_uses_signature_audience_nonce_and_domain(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    from cryptography.hazmat.primitives.asymmetric import rsa
    import jwt

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(jwt, 'PyJWKClient', lambda *a, **kw: SimpleNamespace(
        get_signing_key_from_jwt=lambda token: SimpleNamespace(key=key.public_key()),
    ))
    now = datetime.now(timezone.utc)
    claims = {
        'iat': now, 'exp': now + timedelta(minutes=5), 'iss': 'https://accounts.google.com',
        'aud': 'fixture-client', 'sub': 'fixture-user', 'nonce': 'fixture-nonce',
        'email': 'employee@test.invalid', 'hd': 'test.invalid', 'email_verified': True,
    }
    token = jwt.encode(claims, key, algorithm='RS256')
    assert i.google_claims(token, 'fixture-nonce', 'fixture-client', 'test.invalid')['sub'] == 'fixture-user'
    for replacement in [{'nonce': 'unexpected'}, {'hd': 'other.invalid'}, {'email_verified': False}]:
        invalid = jwt.encode(dict(claims, **replacement), key, algorithm='RS256')
        with pytest.raises(ValueError):
            i.google_claims(invalid, 'fixture-nonce', 'fixture-client', 'test.invalid')
    with pytest.raises(jwt.InvalidAudienceError):
        i.google_claims(token, 'fixture-nonce', 'other-client', 'test.invalid')
