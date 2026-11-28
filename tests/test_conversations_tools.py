from test_persistence_intelligence import users
import app as m

def test_conversation_ownership_and_context(users):
    a,e=users
    assert a.post('/api/documents',json={'title':'Orchid policy','body':'orchid watering guidance','visibility':'staff'}).status_code==200
    cid=e.post('/api/conversations',json={'title':'Test'}).json()['id']
    assert a.get(f'/api/conversations/{cid}').status_code==404
    assert e.post(f'/api/conversations/{cid}/turns',json={'prompt':'orchid'}).status_code==200
    r=e.post(f'/api/conversations/{cid}/turns',json={'prompt':'tell me more'})
    assert r.status_code==200 and 'orchid' in r.json()['answer']
    assert len(e.get(f'/api/conversations/{cid}').json())==2
    assert e.delete(f'/api/conversations/{cid}').status_code==200
    assert e.get(f'/api/conversations/{cid}').status_code==404

def test_agent_tool_scope(users):
    a,e=users
    pid=a.post('/api/agent-profiles',json={'name':'Ops','department':'operations'}).json()['id']
    path=f'/api/agent-profiles/{pid}/tools'
    assert e.post(path,json={'tool':'record_summary','argument':'applications'}).status_code==403
    assert a.post(path,json={'tool':'record_summary','argument':'finance'}).status_code==403
    assert a.post(path,json={'tool':'shell','argument':'whoami'}).status_code==422
    r=a.post(path,json={'tool':'request_review','argument':'Review a local record'})
    assert r.status_code==200 and r.json()['result']['status']=='pending'
    assert r.json()['external_execution'] is False
