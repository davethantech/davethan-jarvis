from test_app import clients

def test_update(clients):
 a,e=clients;i=a.post('/api/records',json={'kind':'projects','name':'Old','status':'open'}).json()['id'];b={'name':'New','status':'done'}
 assert e.patch(f'/api/records/projects/{i}',json=b).status_code==403
 assert a.patch(f'/api/records/projects/{i}',json=b).status_code==200
 assert a.get('/api/records/projects').json()[0]['name']=='New'
def test_ranked_acl(clients):
 a,e=clients;a.post('/api/documents',json={'title':'Hosting guide','body':'Server maintenance','visibility':'admin'})
 assert e.get('/api/knowledge/ranked?q=hosting').json()==[]
 assert a.get('/api/knowledge/ranked?q=hosting').json()[0]['score']>0
def test_workflows(clients):
 a,e=clients;assert len(a.get('/api/workflow-catalog').json())==20
 assert e.post('/api/workflow-catalog/WF01/run').status_code==403
 for w in a.get('/api/workflow-catalog').json(): assert a.post('/api/workflow-catalog/'+w['id']+'/run').json()['external_execution'] is False
 assert len(a.get('/api/workflow-runs').json())==20
 assert a.post('/api/workflow-catalog/UNKNOWN/run').status_code==404
def test_agents(clients):
 a,e=clients;data={'name':'Operations','department':'operations'}
 assert e.post('/api/agent-profiles',json=data).status_code==403
 assert a.post('/api/agent-profiles',json=data).json()['execution']=='disabled'
 assert len(a.get('/api/agent-profiles').json())==1
def test_briefing(clients):
 a,e=clients;a.post('/api/records',json={'kind':'finance','name':'Restricted','status':'open'})
 assert 'finance' not in e.get('/api/briefing').json()['counts']
 assert a.get('/api/briefing').json()['counts']['finance']==1
