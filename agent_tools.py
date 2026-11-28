"""Bounded, explicitly selected tools. No arbitrary code or external actions."""
from typing import Literal
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from intelligence import DEPARTMENTS

TOOLS={'record_summary':'read','knowledge_lookup':'read','request_review':'read'}

class ToolCall(BaseModel):
    tool:Literal['record_summary','knowledge_lookup','request_review']
    argument:str=Field(min_length=1,max_length=4000)

def profile_department(c, pid):
    profile = c.execute('SELECT department FROM agent_profiles WHERE id=?', (pid,)).fetchone()
    if not profile or profile['department'] not in DEPARTMENTS:
        raise HTTPException(404, 'Unknown profile')
    return profile['department']


def allowed_modules(m, department, user):
    allowed = set(DEPARTMENTS[department])
    return allowed if user['role'] == 'admin' else allowed - m.RESTRICTED


def read_tool(m, c, department, u, call):
    if TOOLS.get(call.tool) not in m.ROLES.get(u['role'], set()):
        raise HTTPException(403, 'Tool permission denied')
    if call.tool == 'record_summary':
        if call.argument not in allowed_modules(m, department, u):
            raise HTTPException(403, 'Department scope denied')
        return {r['status']: r['n'] for r in c.execute('''SELECT status,count(*) n
            FROM records WHERE kind=? GROUP BY status''', (call.argument,))}
    if call.tool == 'knowledge_lookup':
        from enterprise import rank
        docs = [dict(r) for r in c.execute("SELECT * FROM documents WHERE visibility='staff' ORDER BY id DESC LIMIT 500")]
        return [{'id': d['id'], 'title': d['title'], 'excerpt': d['body'][:1200]}
                for d in rank(call.argument, docs)]
    raise HTTPException(403, 'Tool requires explicit human action')


def install(m):
    @m.app.get('/api/agent-tools')
    def catalog(u=Depends(m.perm('manage'))):
        return [{'name':name,'external_execution':False} for name in TOOLS]

    @m.app.post('/api/agent-profiles/{pid}/tools')
    def run(pid:int,b:ToolCall,u=Depends(m.perm('manage'))):
        with m.db() as c:
            department = profile_department(c, pid)
            if b.tool != 'request_review':
                result = read_tool(m, c, department, u, b)
            else:
                import json
                raw=json.dumps({'profile_id':pid,'review_note':b.argument},sort_keys=True,separators=(',',':'))
                action='record.change'
                aid=c.execute('INSERT INTO approvals(actor,action,payload,payload_hash,status,created) VALUES(?,?,?,?,?,?)',(u['id'],action,raw,m.digest(action+'|'+raw),'pending',m.now())).lastrowid
                result={'approval_id':aid,'status':'pending','execution_enabled':False}
            m.audit(c,u['id'],'agent.tool',{'profile_id':pid,'tool':b.tool})
        return {'tool':b.tool,'result':result,'external_execution':False}
