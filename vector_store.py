"""Persistent pgvector retrieval. Only staff-visible documents are indexed.

External embedding requires explicit opt-in. No restricted documents leave the
database. The application never creates the PostgreSQL vector extension itself.
"""
import hashlib
import math
import os
import httpx
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from integrations import embeddings, config, enabled

def fingerprint(doc):
    return hashlib.sha256((doc['title']+'\n'+doc['body']).encode()).hexdigest()

def literal(vector):
    if not vector or len(vector)>16000 or any(not math.isfinite(x) for x in vector):
        raise ValueError('Invalid vector')
    if not any(vector):
        raise ValueError('Zero vector')
    return '['+','.join(str(float(x)) for x in vector)+']'

def require_pg(c):
    if getattr(c,'dialect','')!='postgresql':
        raise HTTPException(503,'Vector storage requires PostgreSQL with pgvector')

def settings():
    enabled('JARVIS_VECTOR_ENABLED')
    enabled('JARVIS_EMBEDDINGS_ENABLED')
    model,=config('OPENAI_EMBEDDING_MODEL')
    return model

def index(m, document_id, actor):
    model=settings()
    with m.db() as c:
        require_pg(c)
        doc=c.execute("SELECT * FROM documents WHERE id=? AND visibility='staff'",(document_id,)).fetchone()
        if not doc: raise HTTPException(404,'No eligible document')
        doc=dict(doc)
    try:
        vec=literal(embeddings([(doc['title']+'\n'+doc['body'])[:6000]])[0])
    except (httpx.HTTPError,ValueError,KeyError,TypeError,IndexError):
        raise HTTPException(502,'Embedding provider failed')
    with m.db() as c:
        require_pg(c)
        current=c.execute("SELECT * FROM documents WHERE id=? AND visibility='staff' FOR UPDATE",(document_id,)).fetchone()
        if not current or fingerprint(current)!=fingerprint(doc):
            raise HTTPException(409,'Document changed during indexing')
        c.execute('INSERT INTO document_vectors(document_id,model,content_hash,embedding) VALUES(?,?,?,?::vector) ON CONFLICT(document_id) DO UPDATE SET model=excluded.model,content_hash=excluded.content_hash,embedding=excluded.embedding',(document_id,model,fingerprint(doc),vec))
        m.audit(c,actor,'vector.indexed',{'document_id':document_id,'model':model})
    return {'document_id':document_id,'indexed':True,'model':model}

def search(m, prompt):
    model=settings()
    with m.db() as c: require_pg(c)
    try:
        vector=embeddings([prompt])[0]
        query=literal(vector)
    except (httpx.HTTPError,ValueError,KeyError,TypeError,IndexError):
        raise HTTPException(502,'Embedding provider failed')
    with m.db() as c:
        rows=c.execute("""SELECT d.*,v.content_hash,1-(v.embedding <=> ?::vector) AS score
            FROM document_vectors v JOIN documents d ON d.id=v.document_id
            WHERE d.visibility='staff' AND v.model=? AND vector_dims(v.embedding)=?
            ORDER BY v.embedding <=> ?::vector LIMIT 50""",(query,model,len(vector),query)).fetchall()
    return [dict(r) for r in rows if r['content_hash']==fingerprint(r) and r['score'] is not None and r['score']>0][:5]

class Search(BaseModel):
    prompt:str=Field(min_length=1,max_length=4000)

def install(m):
    @m.app.post('/api/knowledge/index/{document_id}')
    def index_route(document_id:int,u=Depends(m.perm('knowledge'))):
        return index(m,document_id,u['id'])

    @m.app.post('/api/knowledge/vector')
    def search_route(b:Search,u=Depends(m.perm('read'))):
        return [{'id':r['id'],'title':r['title'],'excerpt':r['body'][:1200],'score':r['score']} for r in search(m,b.prompt)]
