"""Local enterprise extensions. External actions deliberately disabled."""
import json, re, math, time, os
from collections import Counter
from datetime import datetime, timezone, timedelta
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

WORKFLOWS=[('WF01','Executive briefing','applications,repositories,projects,incidents','daily'),('WF02','Infrastructure report','applications,incidents','daily'),('WF03','Website availability','applications','event'),('WF04','TLS expiry review','applications','daily'),('WF05','GitHub activity review','repositories','daily'),('WF06','Deployment failure review','repositories,incidents','event'),('WF07','Email classification','support,sales','event'),('WF08','Enquiry routing','sales','event'),('WF09','Sales follow-up','sales','daily'),('WF10','Proposal preparation','sales','manual'),('WF11','Support triage','support','event'),('WF12','Project deadlines','projects','daily'),('WF13','Backup review','applications','event'),('WF14','Renewal reminders','subscriptions','daily'),('WF15','Management report','applications,projects,sales,finance','weekly'),('WF16','Security incident review','incidents','event'),('WF17','Employee onboarding review','hr','manual'),('WF18','Customer onboarding review','sales,projects','manual'),('WF19','Application error review','incidents','event'),('WF20','Knowledge review','','event')]

def tokens(s): return Counter(re.findall(r'\b[a-z0-9]{3,}\b',s.lower()))
def rank(q,docs):
    # Local TF-IDF cosine, lexical vector retrieval, not neural embeddings.
    vectors=[tokens(d['title']+' '+d['body']) for d in docs]; query=tokens(q)
    df=Counter(t for v in vectors for t in v)
    def weight(v): return {t:n*(1+math.log((1+len(docs))/(1+df[t]))) for t,n in v.items()}
    qw=weight(query); qn=math.sqrt(sum(v*v for v in qw.values())) or 1
    scores=[]
    for d,v in zip(docs,vectors):
        w=weight(v); norm=math.sqrt(sum(x*x for x in w.values())) or 1
        score=sum(x*w.get(t,0) for t,x in qw.items())/(qn*norm)
        if score>0: scores.append((score,d))
    return [dict(d,score=round(s,4)) for s,d in sorted(scores,key=lambda x:x[0],reverse=True)[:5]]

class Update(BaseModel):
    name:str=Field(min_length=1,max_length=200)
    status:str=Field(min_length=1,max_length=100)
    notes:str=Field(default='',max_length=4000)
class Agent(BaseModel):
    name:str=Field(min_length=1,max_length=100)
    department:str=Field(pattern='^(operations|sales|support|projects|finance|hr|executive|devops|knowledge)$')
class VoiceText(BaseModel):
    text:str=Field(min_length=1,max_length=4000)

def install(m):
    app=m.app
    import business_reports
    import operational_workflows
    business_reports.install(m)
    operational_workflows.install(m)
    def tables(c):
        # Created by versioned migrations at startup.
        pass
    @app.patch('/api/records/{kind}/{id}')
    def update(kind:str,id:int,b:Update,u=Depends(m.perm('manage'))):
        if kind not in m.KINDS: raise HTTPException(404,'Unknown module')
        with m.db() as c:
            query = 'SELECT name,status,notes FROM records WHERE kind=? AND id=?'
            if getattr(c, 'dialect', '') == 'postgresql':
                query += ' FOR UPDATE'
            else:
                c.execute('BEGIN IMMEDIATE')
            before = c.execute(query, (kind, id)).fetchone()
            if not before:
                raise HTTPException(404, 'Record not found')
            c.execute('UPDATE records SET name=?,status=?,notes=? WHERE kind=? AND id=?',
                      (b.name, b.status, b.notes, kind, id))
            m.audit(c, u['id'], 'record.updated', {
                'kind': kind, 'id': id,
                'changed_fields': [field for field in ('name', 'status', 'notes')
                                   if before[field] != getattr(b, field)],
            })
        return {'id':id,'updated':True}
    @app.get('/api/knowledge/ranked')
    def ranked(q:str='',u=Depends(m.perm('read'))):
        with m.db() as c: docs=[dict(r) for r in c.execute('SELECT * FROM documents WHERE visibility=? OR ?=1',('staff',int(u['role']=='admin')))]
        return [{'id':d['id'],'title':d['title'],'excerpt':d['body'][:1200],'score':d['score']} for d in rank(q[:4000],docs)]
    @app.get('/api/workflow-catalog')
    def catalog(u=Depends(m.perm('manage'))):
        return [{'id':i,'name':n,'sources':s.split(',') if s else [],'planned_trigger':t,'mode':'manual local review','external_execution':False} for i,n,s,t in WORKFLOWS]
    @app.post('/api/workflow-catalog/{id}/run')
    def run(id:str,u=Depends(m.perm('manage'))):
        w=next((w for w in WORKFLOWS if w[0]==id),None)
        if not w: raise HTTPException(404,'Unknown workflow')
        with m.db() as c:
            tables(c); result={'name':w[1],'mode':'local records only','sources':{},'external_execution':False,'limitations':'No live checks, mail delivery, onboarding or external actions performed.'}
            for kind in filter(None,w[2].split(',')):
                rows=c.execute('SELECT status,count(*) n FROM records WHERE kind=? GROUP BY status',(kind,)).fetchall();result['sources'][kind]={r['status']:r['n'] for r in rows}
            if id=='WF20': result['document_count']=c.execute('SELECT count(*) FROM documents').fetchone()[0]
            c.execute('INSERT INTO workflow_runs(workflow,actor,result,created) VALUES(?,?,?,?)',(id,u['id'],json.dumps(result),m.now()));m.audit(c,u['id'],'workflow.local_review',{'workflow':id})
        return result
    @app.get('/api/workflow-runs')
    def runs(u=Depends(m.perm('manage'))):
        with m.db() as c:
            tables(c);return [dict(r) for r in c.execute('SELECT * FROM workflow_runs ORDER BY id DESC LIMIT 100')]
    @app.post('/api/agent-profiles')
    def agent(b:Agent,u=Depends(m.perm('manage'))):
        with m.db() as c:
            tables(c);i=c.execute('INSERT INTO agent_profiles(name,department,created) VALUES(?,?,?)',(b.name,b.department,m.now())).lastrowid;m.audit(c,u['id'],'agent.created',{'id':i})
        return {'id':i,'execution':'disabled'}
    @app.get('/api/agent-profiles')
    def agents(u=Depends(m.perm('manage'))):
        with m.db() as c:
            tables(c);return [dict(r) for r in c.execute('SELECT * FROM agent_profiles ORDER BY id DESC')]
    @app.get('/api/briefing')
    def briefing(u=Depends(m.perm('read'))):
        d=m.dashboard(u);return {'as_of':m.now(),'source':'local records only','counts':d['counts'],'pending_approvals':d['pending_approvals'],'live_data':False}

    m.voice_services.update(briefing=briefing, agents=agents)
