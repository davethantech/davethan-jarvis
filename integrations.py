"""Opt-in adapters. No production writes, credentials never returned to browser."""
import os, ssl, imaplib, email, secrets, time, hashlib, base64, json, math
from email import policy
from urllib.parse import urlencode, urlsplit
import httpx
from fastapi import Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from credentials import secret

def enabled(name):
    if os.getenv(name)!='1': raise HTTPException(503,'Integration disabled')
def config(*names):
    v=[secret(n) for n in names]
    if not all(v): raise HTTPException(503,'Integration configuration incomplete')
    return v

def mail_preview():
    enabled('JARVIS_MAIL_ENABLED'); username,password=config('MAIL_USERNAME','MAIL_PASSWORD')
    with imaplib.IMAP4_SSL('imap.hostinger.com',993,ssl_context=ssl.create_default_context(),timeout=15) as im:
        im.login(username,password); status,_=im.select('INBOX',readonly=True)
        if status!='OK': raise RuntimeError('Mailbox unavailable')
        status,ids=im.uid('search',None,'ALL')
        if status!='OK': raise RuntimeError('Search failed')
        out=[]
        for uid in ids[0].split()[-20:][::-1]:
            status,data=im.uid('fetch',uid,'(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])')
            if status!='OK': continue
            raw=next((x[1] for x in data if isinstance(x,tuple)),b'')
            msg=email.message_from_bytes(raw,policy=policy.default)
            subject=str(msg.get('subject',''))[:300]; s=subject.lower()
            category=next((k for k,terms in [('security',('security','phishing','alert')),('support',('error','outage','support')),('finance',('invoice','payment')),('sales',('proposal','enquiry','quote'))] if any(t in s for t in terms)),'general')
            out.append({'uid':uid.decode(),'from':str(msg.get('from',''))[:300],'subject':subject,'date':str(msg.get('date',''))[:100],'category':category})
        return out

def embeddings(texts):
    enabled('JARVIS_EMBEDDINGS_ENABLED'); key,model=config('OPENAI_API_KEY','OPENAI_EMBEDDING_MODEL')
    r=httpx.post('https://api.openai.com/v1/embeddings',headers={'Authorization':'Bearer '+key},json={'model':model,'input':texts},timeout=30);r.raise_for_status()
    rows=sorted(r.json()['data'],key=lambda x:x['index']); vectors=[x['embedding'] for x in rows]
    if len(vectors)!=len(texts) or not vectors or not vectors[0] or any(len(v)!=len(vectors[0]) or any(not math.isfinite(x) for x in v) for v in vectors): raise ValueError('Invalid embeddings')
    return vectors

def cosine(a,b):
    if len(a)!=len(b): raise ValueError('Dimension mismatch')
    return sum(x*y for x,y in zip(a,b))/(math.sqrt(sum(x*x for x in a))*math.sqrt(sum(y*y for y in b)) or 1)

def n8n_status():
    from n8n_lifecycle import _request
    payload = _request('GET', '/workflows', params={'limit': 100})
    rows = payload.get('data')
    if not isinstance(rows, list):
        raise ValueError('Unexpected n8n workflow response')
    return [{'id': str(x['id']), 'name': str(x['name']),
             'active': bool(x.get('active', False))} for x in rows]

def google_claims(token,nonce,client,domain):
    import jwt
    jwks=jwt.PyJWKClient('https://www.googleapis.com/oauth2/v3/certs',timeout=10)
    claims=jwt.decode(token,jwks.get_signing_key_from_jwt(token).key,algorithms=['RS256'],audience=client,issuer=['https://accounts.google.com','accounts.google.com'],options={'require':['exp','iat','sub','nonce','email']})
    if claims.get('nonce')!=nonce or claims.get('hd','').lower()!=domain.lower() or claims.get('email_verified') is not True: raise ValueError('Identity rejected')
    return claims

class Query(BaseModel):
    prompt:str=Field(min_length=1,max_length=4000)

def install(m):
    app=m.app
    @app.get('/api/integrations')
    def status(u=Depends(m.perm('manage'))):
        result = {
            x: {'enabled': os.getenv(k) == '1', 'verified': False}
            for x, k in [
                ('google', 'JARVIS_GOOGLE_ENABLED'),
                ('mail', 'JARVIS_MAIL_ENABLED'),
                ('semantic', 'JARVIS_EMBEDDINGS_ENABLED'),
                ('n8n', 'JARVIS_N8N_ENABLED'),
            ]
        }
        if result['n8n']['enabled']:
            try:
                workflows = n8n_status()
                result['n8n'].update({
                    'verified': True,
                    'status': 'connected',
                    'workflow_count': len(workflows),
                })
            except HTTPException:
                result['n8n'].update({'verified': False, 'status': 'unavailable'})
        return result
    @app.get('/api/mail/preview')
    def mail(u=Depends(m.perm('manage'))):
        try: return mail_preview()
        except HTTPException: raise
        except (OSError,RuntimeError,imaplib.IMAP4.error,ValueError): raise HTTPException(502,'Mailbox read failed')
    @app.get('/api/n8n/workflows')
    def workflows(u=Depends(m.perm('manage'))):
        try: return n8n_status()
        except HTTPException: raise
        except (httpx.HTTPError,ValueError,KeyError,TypeError): raise HTTPException(502,'n8n read failed')
    @app.post('/api/knowledge/semantic')
    def semantic(b:Query,u=Depends(m.perm('read'))):
        enabled('JARVIS_EMBEDDINGS_ENABLED')
        with m.db() as c: docs=[dict(r) for r in c.execute('SELECT * FROM documents WHERE visibility=? OR ?=1 ORDER BY id DESC LIMIT 50',('staff',int(u['role']=='admin')))]
        if not docs: return []
        # Explicit external-data opt-in. No restricted/admin documents leave the system.
        docs=[d for d in docs if d['visibility']=='staff']
        if not docs:return []
        try:
            vectors=embeddings([b.prompt]+[(d['title']+' '+d['body'])[:6000] for d in docs]); scores=[(cosine(vectors[0],v),d) for v,d in zip(vectors[1:],docs)]
            return [{'id':d['id'],'title':d['title'],'excerpt':d['body'][:1200],'score':round(s,4)} for s,d in sorted(scores,key=lambda x:x[0],reverse=True)[:5]]
        except HTTPException:raise
        except (httpx.HTTPError,ValueError,KeyError,TypeError):raise HTTPException(502,'Embedding request failed')
    @app.get('/api/auth/google/start')
    def start():
        enabled('JARVIS_GOOGLE_ENABLED'); client,redirect,domain=config('GOOGLE_CLIENT_ID','GOOGLE_REDIRECT_URI','GOOGLE_ALLOWED_DOMAIN')
        if urlsplit(redirect).scheme!='https':raise HTTPException(503,'HTTPS callback required')
        state,nonce,verifier=[secrets.token_urlsafe(32) for _ in range(3)]
        with m.db() as c:
            c.execute('DELETE FROM oidc_states WHERE expires<?',(int(time.time()),))
            c.execute('INSERT INTO oidc_states VALUES(?,?,?,?)',(state,nonce,verifier,int(time.time())+300))
        challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        r=RedirectResponse('https://accounts.google.com/o/oauth2/v2/auth?'+urlencode({'client_id':client,'redirect_uri':redirect,'response_type':'code','scope':'openid email profile','state':state,'nonce':nonce,'hd':domain,'code_challenge':challenge,'code_challenge_method':'S256'}))
        r.set_cookie('jarvis_oidc',state,secure=True,httponly=True,samesite='lax',max_age=300);return r
    @app.get('/api/auth/google/callback')
    def callback(request:Request,code:str='',state:str=''):
        enabled('JARVIS_GOOGLE_ENABLED'); client,secret,redirect,domain=config('GOOGLE_CLIENT_ID','GOOGLE_CLIENT_SECRET','GOOGLE_REDIRECT_URI','GOOGLE_ALLOWED_DOMAIN')
        if not state or state!=request.cookies.get('jarvis_oidc') or not code:raise HTTPException(400,'Invalid OAuth state')
        with m.db() as c:
            row = c.execute(
                'DELETE FROM oidc_states WHERE state=? AND expires>? RETURNING nonce, verifier',
                (state, int(time.time())),
            ).fetchone()
            if not row:raise HTTPException(400,'Expired OAuth state')
        try:
            resp=httpx.post('https://oauth2.googleapis.com/token',data={'client_id':client,'client_secret':secret,'code':code,'redirect_uri':redirect,'grant_type':'authorization_code','code_verifier':row['verifier']},timeout=15);resp.raise_for_status();claims=google_claims(resp.json()['id_token'],row['nonce'],client,domain)
        except Exception:raise HTTPException(401,'Google authentication failed')
        with m.db() as c:
            u=c.execute('SELECT * FROM users WHERE email=? AND active=1',(claims['email'].lower(),)).fetchone()
            if not u:raise HTTPException(403,'Account not provisioned')
            c.execute(
                'INSERT INTO oidc_links(subject, user_id) VALUES(?, ?) ON CONFLICT DO NOTHING',
                (claims['sub'], u['id']),
            )
            link=c.execute('SELECT subject FROM oidc_links WHERE user_id=?',(u['id'],)).fetchone()
            if not link or link['subject'] != claims['sub']:
                raise HTTPException(403, 'Identity mismatch')
            token,csrf=secrets.token_urlsafe(32),secrets.token_urlsafe(32);c.execute("INSERT INTO sessions(token,user_id,csrf,expires,auth_method) VALUES(?,?,?,?,'google')",(m.digest(token),u['id'],csrf,int(time.time())+3600));m.audit(c,u['id'],'login.google')
        from runtime_health import heartbeat
        heartbeat(os.getenv('JARVIS_GOOGLE_SSO_STATUS_FILE'), 'ok')
        r=RedirectResponse('/');r.delete_cookie('jarvis_oidc');r.set_cookie('jarvis_session',token,secure=True,httponly=True,samesite='strict',max_age=3600);return r
