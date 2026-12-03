"""Davethan Jarvis API with gated, independently approved production actions."""
import os, secrets, hashlib, hmac, json, time, urllib.request, urllib.error
from contextlib import contextmanager, asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from datetime import datetime, timezone
import asyncio
import logging
import audit_integrity
import production_readiness
import hosted_voice
from credentials import secret

ROOT=Path(__file__).parent
DB=os.getenv('JARVIS_DB',str(ROOT/'jarvis.db'))
ph=PasswordHasher()
@asynccontextmanager
async def lifespan(app):
    init()

    async def expire_voice_leases():
        while True:
            try:
                await asyncio.to_thread(hosted_voice.sweep, sys.modules[__name__])
            except Exception:
                logging.getLogger(__name__).error('Hosted voice lease sweep failed')
            await asyncio.sleep(5)

    sweep = asyncio.create_task(expire_voice_leases())
    try:
        yield
    finally:
        sweep.cancel()
        await asyncio.gather(sweep, return_exceptions=True)
app=FastAPI(lifespan=lifespan,title='Davethan Jarvis',version='0.4.0',docs_url=None,redoc_url=None,openapi_url=None)
if hosts := os.getenv('JARVIS_ALLOWED_HOSTS', '').strip():
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[host.strip() for host in hosts.split(',')])
ROLES={'admin':{'read','audit','manage','approve','knowledge','chat'},'leadership':{'read','audit','approve','chat'},'employee':{'read','chat'}}
KINDS={'applications','repositories','incidents','workflows','sales','projects','support','finance','hr','subscriptions'}
# Restrict confidential modules to administrators in this pilot.
RESTRICTED={'sales','finance','hr','support'}
from persistence import connect, migrate
@contextmanager
def db():
    with connect(DB) as c:
        yield c
def now(): return datetime.now(timezone.utc).isoformat()
def digest(v): return hashlib.sha256(v.encode()).hexdigest()
def audit(c,actor,event,details=None):
    audit_integrity.append(c, actor, event, json.dumps(details or {}, sort_keys=True), now())
def init():
    with db() as c:
        migrate(c)

def bootstrap(email,password,role='admin'):
    if role not in ROLES or len(password)<14: raise ValueError('Known role and password >=14 characters required')
    init()
    with db() as c:
        c.execute('INSERT INTO users(email,password,role) VALUES(?,?,?)',(email.strip().lower(),ph.hash(password),role)); audit(c,None,'user.provisioned',{'role':role})
@app.middleware('http')
async def security(request,call_next):
    response=await call_next(request)
    response.headers.update({'X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Referrer-Policy':'no-referrer','Cache-Control':'no-store','Content-Security-Policy':"default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
    response.headers['Permissions-Policy'] = 'microphone=(self), display-capture=(self), camera=(), geolocation=()'
    return response
class Login(BaseModel):
    email:str=Field(max_length=254); password:str=Field(max_length=128)
def current(request:Request):
    token=request.cookies.get('jarvis_session','')
    with db() as c:
        query = 'SELECT u.id,u.email,u.role,s.csrf FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>? AND u.active=1'
        if os.getenv('JARVIS_REQUIRE_GOOGLE_SSO') == '1':
            query += " AND s.auth_method='google'"
        u=c.execute(query,(digest(token),int(time.time()))).fetchone()
    if not u: raise HTTPException(401,'Sign in required')
    if request.method not in ('GET', 'HEAD', 'OPTIONS'):
        csrf = request.headers.get('X-CSRF-Token', '')
        if not csrf.isascii() or not hmac.compare_digest(csrf, u['csrf']):
            raise HTTPException(403, 'CSRF validation failed')
    return dict(u)
def perm(p):
    def check(u=Depends(current)):
        if p not in ROLES.get(u['role'],set()): raise HTTPException(403,'Permission denied')
        return u
    return check
@app.get('/')
def index(): return FileResponse(ROOT/'static/index.html')
@app.get('/app.js')
def js(): return FileResponse(ROOT/'static/app.js',media_type='application/javascript')
@app.get('/style.css')
def css(): return FileResponse(ROOT/'static/style.css',media_type='text/css')
@app.get('/personal.js')
@app.get('/personal.css')
@app.get('/manifest.webmanifest')
@app.get('/jarvis-sw.js')
@app.get('/offline.html')
@app.get('/jarvis-192.png')
@app.get('/jarvis-512.png')
def personal_asset(request: Request):
    name = request.url.path[1:]
    content_types = {'.js': 'application/javascript', '.css': 'text/css',
                     '.webmanifest': 'application/manifest+json', '.html': 'text/html', '.png': 'image/png'}
    return FileResponse(ROOT / 'static' / name, media_type=content_types[Path(name).suffix])
@app.get('/api/health')
def health():
    with db() as c: c.execute('SELECT 1').fetchone()
    readiness = production_readiness.evaluate(sys.modules[__name__], deep=True, verify_integrations=True)
    return {'status':'ok','mode':readiness['mode'],'production_actions':readiness['production_actions']}

@app.get('/api/runtime')
def runtime_configuration():
    return {'google_sso_required': os.getenv('JARVIS_REQUIRE_GOOGLE_SSO') == '1'}

@app.get('/api/production/readiness')
def production_readiness_status(u=Depends(perm('manage'))):
    return production_readiness.evaluate(sys.modules[__name__], deep=True, verify_integrations=True)

@app.post('/api/login')
def login(body:Login,request:Request,response:Response):
    if os.getenv('JARVIS_REQUIRE_GOOGLE_SSO') == '1':
        raise HTTPException(403,'Password sign-in is disabled. Continue with Google Workspace.')
    email=body.email.strip().lower(); key=digest(email+'|'+(request.client.host if request.client else 'unknown')); t=int(time.time())
    with db() as c:
        attempt = c.execute(
            """INSERT INTO attempts(key, count, until) VALUES(?, 1, ?)
            ON CONFLICT(key) DO UPDATE SET
                count=CASE WHEN attempts.until>? THEN attempts.count+1 ELSE 1 END,
                until=CASE WHEN attempts.until>? THEN attempts.until ELSE excluded.until END
            WHERE attempts.until<=? OR attempts.count<5""",
            (key, t + 300, t, t, t),
        )
        if attempt.rowcount != 1:
            raise HTTPException(429, 'Retry later')
        u=c.execute('SELECT * FROM users WHERE email=? AND active=1',(email,)).fetchone()
        try: valid=bool(u and ph.verify(u['password'],body.password))
        except (VerificationError,InvalidHashError): valid=False
        if not valid: audit(c,None,'login.failed')
        else:
            token=secrets.token_urlsafe(32); csrf=secrets.token_urlsafe(32)
            c.execute('DELETE FROM attempts WHERE key=?',(key,)); c.execute("INSERT INTO sessions(token,user_id,csrf,expires,auth_method) VALUES(?,?,?,?, 'password')",(digest(token),u['id'],csrf,t+3600)); audit(c,u['id'],'login.success')
    if not valid: raise HTTPException(401,'Invalid credentials')
    response.set_cookie('jarvis_session',token,httponly=True,samesite='strict',secure=os.getenv('JARVIS_SECURE_COOKIE','0')=='1',max_age=3600)
    return {'email':u['email'],'role':u['role'],'csrf':csrf}
@app.get('/api/me')
def me(u=Depends(current)): return u
@app.post('/api/logout')
def logout(request:Request,response:Response,u=Depends(current)):
    with db() as c: c.execute('DELETE FROM sessions WHERE token=?',(digest(request.cookies['jarvis_session']),)); audit(c,u['id'],'logout')
    response.delete_cookie('jarvis_session'); return {'ok':True}
def integration_configuration(flag, required=()):
    if os.getenv(flag) != '1':
        return 'not enabled'
    try:
        missing = [name for name in required if not secret(name).strip()]
    except RuntimeError:
        return 'invalid credential configuration'
    if missing:
        return 'enabled; missing credentials: ' + ', '.join(missing)
    return 'configured; connection not verified'


@app.get('/api/dashboard')
def dashboard(u=Depends(perm('read'))):
    with db() as c:
        counts={r['kind']:r['n'] for r in c.execute('SELECT kind,count(*) n FROM records GROUP BY kind') if r['kind'] not in RESTRICTED or u['role']=='admin'}
        pending=c.execute("SELECT count(*) FROM approvals WHERE status='pending' AND (actor IS NOT NULL OR ?=1)",(int(u['role']=='admin'),)).fetchone()[0] if 'approve' in ROLES[u['role']] else None
    integrations = {
        'Google Workspace': integration_configuration(
            'JARVIS_GOOGLE_ENABLED',
            ('GOOGLE_CLIENT_ID', 'GOOGLE_CLIENT_SECRET', 'GOOGLE_REDIRECT_URI', 'GOOGLE_ALLOWED_DOMAIN'),
        ),
        'Hostinger Mail': integration_configuration(
            'JARVIS_MAIL_ENABLED', ('MAIL_USERNAME', 'MAIL_PASSWORD'),
        ),
        'GitHub': integration_configuration(
            'JARVIS_GITHUB_ACTIVITY_ENABLED', ('JARVIS_GITHUB_ACTIVITY_REPO',),
        ),
        'n8n': integration_configuration('JARVIS_N8N_ENABLED', ('JARVIS_N8N_URL', 'N8N_API_KEY')),
        'production monitoring': 'not implemented',
    }
    readiness = production_readiness.evaluate(sys.modules[__name__], deep=True)
    return {'counts':counts,'pending_approvals':pending,'integrations':integrations,
            'production_actions':readiness['production_actions'],'production_mode':readiness['mode']}
class Record(BaseModel):
    kind:str; name:str=Field(min_length=1,max_length=200); status:str=Field(max_length=100); notes:str=Field(default='',max_length=4000)
@app.get('/api/records/{kind}')
def records(kind:str,u=Depends(perm('read'))):
    if kind not in KINDS: raise HTTPException(404,'Unknown module')
    if kind in RESTRICTED and u['role']!='admin': raise HTTPException(403,'Restricted module')
    with db() as c: return [dict(r) for r in c.execute('SELECT * FROM records WHERE kind=? ORDER BY id DESC LIMIT 200',(kind,))]
@app.post('/api/records')
def create_record(b:Record,u=Depends(perm('manage'))):
    if b.kind not in KINDS: raise HTTPException(400,'Unknown module')
    with db() as c:
        i=c.execute('INSERT INTO records(kind,name,status,notes,created) VALUES(?,?,?,?,?)',(b.kind,b.name,b.status,b.notes,now())).lastrowid; audit(c,u['id'],'record.created',{'id':i,'kind':b.kind})
    return {'id':i}
class Doc(BaseModel):
    title:str=Field(min_length=1,max_length=200); body:str=Field(min_length=1,max_length=30000); visibility:str='staff'
@app.post('/api/documents')
def add_doc(b:Doc,u=Depends(perm('knowledge'))):
    if b.visibility not in ('staff','admin'): raise HTTPException(400,'Invalid visibility')
    with db() as c:
        i=c.execute('INSERT INTO documents(title,body,visibility,created) VALUES(?,?,?,?)',(b.title,b.body,b.visibility,now())).lastrowid; audit(c,u['id'],'document.created',{'id':i})
    return {'id':i}
def retrieve(q,u):
    terms={x.lower().strip('.,?!') for x in q.split() if len(x)>3}
    with db() as c: rows=[dict(r) for r in c.execute('SELECT * FROM documents WHERE visibility=? OR ?=1',('staff',int(u['role']=='admin')))]
    return sorted([r for r in rows if any(t in (r['title']+' '+r['body']).lower() for t in terms)],key=lambda r:sum(t in (r['title']+' '+r['body']).lower() for t in terms),reverse=True)[:3]
@app.get('/api/knowledge')
def knowledge(q:str='',u=Depends(perm('read'))): return [{ 'id':r['id'],'title':r['title'],'excerpt':r['body'][:1200]} for r in retrieve(q,u)]
class Chat(BaseModel):
    prompt:str=Field(min_length=1,max_length=4000)
@app.post('/api/chat')
def chat(b:Chat,u=Depends(perm('chat'))):
    docs=retrieve(b.prompt,u); sources=[{'id':r['id'],'title':r['title']} for r in docs]
    # Offline mode deliberately reports excerpts, never invents AI results.
    answer='No matching authorised documents. Live integrations are not configured.' if not docs else '\n\n'.join(f"[{r['id']}] {r['title']}: {r['body'][:1200]}" for r in docs)
    mode='local keyword retrieval; no LLM call'
    # Explicit opt-in: only user prompt is sent; stored company documents stay local.
    if os.getenv('JARVIS_AI_ENABLED')=='1':
        key=secret('OPENAI_API_KEY'); model=os.getenv('OPENAI_MODEL','')
        if not key or not model: raise HTTPException(503,'AI provider is not configured')
        import httpx
        try:
            r=httpx.post('https://api.openai.com/v1/chat/completions',headers={'Authorization':'Bearer '+key},json={'model':model,'messages':[{'role':'system','content':'You are Davethan Jarvis. No company systems or tools are connected. Never claim live data or completed actions.'},{'role':'user','content':b.prompt}],'max_completion_tokens':500},timeout=30)
            r.raise_for_status(); answer=r.json()['choices'][0]['message']['content']; mode='hosted AI; prompt only, no company documents or tools'; sources=[]
        except (httpx.HTTPError,KeyError,IndexError,TypeError,ValueError): raise HTTPException(502,'AI provider request failed')
    with db() as c: audit(c,u['id'],'knowledge.query',{'sources':[r['id'] for r in docs],'mode':mode})
    return {'answer':answer,'sources':sources,'mode':mode}
class Action(BaseModel):
    action:str=Field(max_length=80); payload:dict
@app.post('/api/approvals')
def request_action(b:Action,u=Depends(perm('read'))):
    if b.action not in ('email.send','deployment.request','record.change'): raise HTTPException(400,'Action not supported')
    raw=json.dumps(b.payload,sort_keys=True,separators=(',',':'))
    if len(raw)>12000: raise HTTPException(413,'Payload too large')
    with db() as c:
        i=c.execute('INSERT INTO approvals(actor,action,payload,payload_hash,status,created) VALUES(?,?,?,?,?,?)',(u['id'],b.action,raw,digest(b.action+'|'+raw),'pending',now())).lastrowid; audit(c,u['id'],'approval.requested',{'id':i})
    return {'id':i,'status':'pending','execution_enabled':False}
@app.get('/api/approvals')
def approvals(u=Depends(current)):
    with db() as c:
        return [dict(r) for r in c.execute('''SELECT * FROM approvals
            WHERE actor=? OR (?=1 AND (actor IS NOT NULL OR ?=1)) ORDER BY id DESC LIMIT 200''',
            (u['id'], int('approve' in ROLES[u['role']]), int(u['role']=='admin')))]
class Decision(BaseModel):
    decision:str; payload_hash:str
@app.post('/api/approvals/{id}/decision')
def decide(id:int,b:Decision,u=Depends(perm('approve'))):
    if b.decision not in ('approved','rejected'): raise HTTPException(400,'Invalid decision')
    with db() as c:
        r=c.execute('SELECT * FROM approvals WHERE id=?',(id,)).fetchone()
        if not r: raise HTTPException(404,'Not found')
        if r['actor'] is None and u['role'] != 'admin':
            raise HTTPException(404, 'Not found')
        if r['actor']==u['id']: raise HTTPException(403,'Independent reviewer required')
        if (
            not b.payload_hash.isascii()
            or not hmac.compare_digest(r['payload_hash'], b.payload_hash)
            or not hmac.compare_digest(r['payload_hash'], digest(r['action'] + '|' + r['payload']))
        ):
            raise HTTPException(409, 'Action changed')
        n=c.execute("UPDATE approvals SET status=?,reviewer=? WHERE id=? AND status='pending'",(b.decision,u['id'],id)).rowcount
        if n!=1: raise HTTPException(409,'Already decided')
        audit(c,u['id'],'approval.'+b.decision,{'id':id})
    return {'status':b.decision,'executed':False}
@app.get('/api/github/public')
def github_public(u=Depends(perm('manage'))):
    if os.getenv('JARVIS_PUBLIC_READ_ENABLED')!='1': raise HTTPException(503,'Public network reads disabled')
    import httpx
    try:
        r=httpx.get('https://api.github.com/users/davethantech/repos',params={'per_page':100},headers={'Accept':'application/vnd.github+json'},timeout=10,follow_redirects=False)
        r.raise_for_status(); rows=r.json()
        return [{'name':x['name'],'url':x['html_url'],'language':x.get('language'),'updated':x.get('updated_at')} for x in rows]
    except (httpx.HTTPError,ValueError,KeyError,TypeError): raise HTTPException(502,'GitHub read failed')
@app.get('/api/monitor/public')
def monitor_public(u=Depends(perm('manage'))):
    if os.getenv('JARVIS_PUBLIC_READ_ENABLED')!='1': raise HTTPException(503,'Public network reads disabled')
    import httpx
    results=[]
    for url in ('https://davethan.tech/','https://medicore.davethan.tech/','https://dishstack.davethan.tech/','https://springboarderp.davethan.tech/'):
        start=time.monotonic()
        try:
            with httpx.stream('GET',url,timeout=5,follow_redirects=False) as r:
                results.append({'url':url,'http_status':r.status_code,'response_ms':round((time.monotonic()-start)*1000),'state':'reachable' if 200<=r.status_code<400 else 'http_error'})
        except httpx.HTTPError: results.append({'url':url,'state':'request_failed'})
    return {'checked_at':now(),'results':results,'note':'Public HTTP observation only; not internal application health'}
@app.get('/api/audit')
def audit_list(event: str | None = Query(default=None, max_length=100),
               actor: int | None = Query(default=None, ge=1),
               before: int | None = Query(default=None, ge=1),
               u=Depends(perm('audit'))):
    with db() as c:
        return [dict(r) for r in c.execute('''SELECT * FROM audit
            WHERE (CAST(? AS TEXT) IS NULL OR event=?) AND (CAST(? AS INTEGER) IS NULL OR actor=?)
                AND (CAST(? AS INTEGER) IS NULL OR id<?) ORDER BY id DESC LIMIT 200''',
            (event, event, actor, actor, before, before))]

@app.get('/api/audit/integrity')
def audit_check(u=Depends(perm('manage'))):
    with db() as c:
        return audit_integrity.verify(c)
voice_services = {}
import enterprise
import sys
enterprise.install(sys.modules[__name__])
import integrations
integrations.install(sys.modules[__name__])
import intelligence
intelligence.install(sys.modules[__name__])
import access_admin
access_admin.install(sys.modules[__name__])
import github_activity
github_activity.install(sys.modules[__name__])
import knowledge_import
knowledge_import.install(sys.modules[__name__])
import approved_actions
approved_actions.install(sys.modules[__name__])
import n8n_lifecycle
n8n_lifecycle.install(sys.modules[__name__])
import agent_queue
agent_queue.install(sys.modules[__name__])
import workflow_delivery
workflow_delivery.install(sys.modules[__name__])
import personal_assistant
personal_assistant.install(sys.modules[__name__])
hosted_voice.install(sys.modules[__name__])
import voice_enterprise
voice_enterprise.install(sys.modules[__name__])
if __name__=='__main__':
    import argparse,getpass
    p=argparse.ArgumentParser();p.add_argument('email');p.add_argument('--role',default='admin');a=p.parse_args();bootstrap(a.email,getpass.getpass('New password (14+ characters): '),a.role)
