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

PASSAGE_LENGTH = 1200
PASSAGE_OVERLAP = 150
EMBEDDING_BATCH = 16


def passage_ranges(body):
    for start in range(0, len(body), PASSAGE_LENGTH - PASSAGE_OVERLAP):
        end = min(start + PASSAGE_LENGTH, len(body))
        yield start, end
        if end == len(body):
            break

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
        ranges = list(passage_ranges(doc['body']))
        vectors = []
        dimensions = None
        for offset in range(0, len(ranges), EMBEDDING_BATCH):
            batch = ranges[offset:offset + EMBEDDING_BATCH]
            result = embeddings([doc['title'] + '\n' + doc['body'][start:end]
                                 for start, end in batch])
            if len(result) != len(batch):
                raise ValueError('Invalid embedding count')
            for vector in result:
                if dimensions is None:
                    dimensions = len(vector)
                if len(vector) != dimensions:
                    raise ValueError('Inconsistent embedding dimensions')
                vectors.append(literal(vector))
    except (httpx.HTTPError,ValueError,KeyError,TypeError,IndexError):
        raise HTTPException(502,'Embedding provider failed')
    with m.db() as c:
        require_pg(c)
        current=c.execute("SELECT * FROM documents WHERE id=? AND visibility='staff' FOR UPDATE",(document_id,)).fetchone()
        if not current or fingerprint(current)!=fingerprint(doc):
            raise HTTPException(409,'Document changed during indexing')
        content_hash = fingerprint(doc)
        c.execute('DELETE FROM document_passages WHERE document_id=?', (document_id,))
        for (start, end), vector in zip(ranges, vectors):
            c.execute('''INSERT INTO document_passages
                (document_id,start_offset,end_offset,model,content_hash,embedding)
                VALUES(?,?,?,?,?,?::vector)''',
                (document_id, start, end, model, content_hash, vector))
        c.execute('DELETE FROM document_vectors WHERE document_id=?', (document_id,))
        m.audit(c, actor, 'vector.indexed', {
            'document_id': document_id, 'model': model, 'passages': len(ranges),
        })
    return {'document_id': document_id, 'indexed': True, 'model': model, 'passages': len(ranges)}

def search(m, prompt):
    model=settings()
    with m.db() as c: require_pg(c)
    try:
        vector=embeddings([prompt])[0]
        query=literal(vector)
    except (httpx.HTTPError,ValueError,KeyError,TypeError,IndexError):
        raise HTTPException(502,'Embedding provider failed')
    with m.db() as c:
        rows = c.execute("""WITH stored AS (
                SELECT document_id, start_offset, end_offset, model, content_hash, embedding
                FROM document_passages
                UNION ALL
                SELECT document_id, 0, 1200, model, content_hash, embedding
                FROM document_vectors
            ), scored AS (
                SELECT d.id, d.title, d.visibility, v.start_offset,
                    LEAST(v.end_offset, char_length(d.body)) AS end_offset,
                    substring(d.body FROM v.start_offset + 1 FOR v.end_offset - v.start_offset) AS excerpt,
                    CASE WHEN vector_dims(v.embedding)=? THEN 1-(v.embedding <=> ?::vector) END AS score
                FROM stored v JOIN documents d ON d.id=v.document_id
                WHERE d.visibility='staff' AND v.model=?
                    AND v.content_hash=encode(sha256(convert_to(d.title || chr(10) || d.body, 'UTF8')), 'hex')
            ), best AS (
                SELECT DISTINCT ON (id) * FROM scored
                WHERE score>0 ORDER BY id, score DESC, start_offset
            )
            SELECT * FROM best ORDER BY score DESC, id LIMIT 5""",
            (len(vector), query, model)).fetchall()
    return [dict(row) for row in rows]


def source(row):
    return {key: row[key] for key in ('id', 'title', 'excerpt', 'start_offset', 'end_offset')}

class Search(BaseModel):
    prompt:str=Field(min_length=1,max_length=4000)

def install(m):
    @m.app.post('/api/knowledge/index/{document_id}')
    def index_route(document_id:int,u=Depends(m.perm('knowledge'))):
        return index(m,document_id,u['id'])

    @m.app.post('/api/knowledge/vector')
    def search_route(b:Search,u=Depends(m.perm('read'))):
        return [dict(source(row), score=row['score']) for row in search(m,b.prompt)]
