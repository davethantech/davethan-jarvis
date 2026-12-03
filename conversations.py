"""Owner-scoped conversational retrieval with bounded, persistent AI context."""
import json
import os

from fastapi import Depends, HTTPException
from starlette.responses import StreamingResponse
from pydantic import BaseModel, Field
from enterprise import rank


class NewConversation(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class Turn(BaseModel):
    prompt: str = Field(min_length=1, max_length=4000)


def install(m):
    def owned(c, cid, u, *, writing=False):
        sql = 'SELECT * FROM conversations WHERE id=? AND owner=?'
        if writing:
            if getattr(c, 'dialect', '') == 'postgresql':
                sql += ' FOR UPDATE'
            else:
                c.execute('BEGIN IMMEDIATE')
        row = c.execute(sql, (cid, u['id'])).fetchone()
        if not row:
            raise HTTPException(404, 'Conversation not found')
        return row

    @m.app.post('/api/conversations')
    def create(b: NewConversation, u=Depends(m.perm('chat'))):
        with m.db() as c:
            cid = c.execute(
                'INSERT INTO conversations(owner,title,created) VALUES(?,?,?)',
                (u['id'], b.title, m.now()),
            ).lastrowid
            m.audit(c, u['id'], 'conversation.created', {'id': cid})
        return {'id': cid}

    @m.app.get('/api/conversations')
    def listing(u=Depends(m.perm('chat'))):
        with m.db() as c:
            return [dict(r) for r in c.execute(
                'SELECT id,title,created FROM conversations WHERE owner=? ORDER BY id DESC LIMIT 100',
                (u['id'],),
            )]

    @m.app.get('/api/conversations/{cid}')
    def history(cid: int, u=Depends(m.perm('chat'))):
        with m.db() as c:
            owned(c, cid, u)
            rows = c.execute(
                'SELECT id,prompt,answer,sources,created FROM conversation_turns '
                'WHERE conversation_id=? ORDER BY id DESC LIMIT 100',
                (cid,),
            ).fetchall()
            output = []
            for row in reversed(rows):
                item = dict(row)
                ids = json.loads(item.pop('sources'))
                allowed = all(c.execute(
                    'SELECT id FROM documents WHERE id=? AND (visibility=? OR ?=1)',
                    (doc_id, 'staff', int(u['role'] == 'admin')),
                ).fetchone() for doc_id in ids)
                if not allowed:
                    item['answer'] = 'Historical answer withheld because source access changed.'
                output.append(item)
            return output

    def voice_context(cid, user):
        with m.db() as db:
            owned(db, cid, user)
            rows = db.execute(
                """SELECT answer,sources FROM conversation_turns
                WHERE conversation_id=? ORDER BY id DESC LIMIT 4""", (cid,),
            ).fetchall()
            safe = []
            for row in reversed(rows):
                ids = json.loads(row['sources'])
                if ids and all(db.execute(
                    "SELECT id FROM documents WHERE id=? AND visibility='staff'", (source,),
                ).fetchone() for source in ids):
                    safe.append({'answer': row['answer'][:650], 'source_ids': ids})
            return safe

    m.voice_services['context'] = voice_context

    def record_turn(cid, b, u, personal=False):
        # Read and authorise first. Do not hold a database write lock during a model call.
        with m.db() as c:
            owned(c, cid, u)
            prior_rows = c.execute(
                'SELECT prompt,answer,sources FROM conversation_turns WHERE conversation_id=? '
                'ORDER BY id DESC LIMIT 8', (cid,),
            ).fetchall()
            # Revalidate every historical answer's source permissions before it can be
            # included in a future model prompt. History display and model context must
            # enforce the same current-access boundary.
            prior = []
            for row in reversed(prior_rows):
                source_ids = json.loads(row['sources'])
                allowed = all(c.execute(
                    'SELECT id FROM documents WHERE id=? AND (visibility=? OR ?=1)',
                    (doc_id, 'staff', int(u['role'] == 'admin')),
                ).fetchone() for doc_id in source_ids)
                if allowed:
                    prior.append({'prompt': row['prompt'], 'answer': row['answer']})
            query = b.prompt + ' ' + ' '.join(row['prompt'] for row in prior[-3:])
            docs = [dict(r) for r in c.execute(
                'SELECT * FROM documents WHERE visibility=? OR ?=1 ORDER BY id DESC LIMIT 500',
                ('staff', int(u['role'] == 'admin')),
            )]
            matches = rank(query[:12000], docs)

            style = 'focused'
            if personal:
                saved = c.execute(
                    'SELECT preferences FROM assistant_preferences WHERE owner=?', (u['id'],),
                ).fetchone()
                if saved:
                    style = json.loads(saved['preferences']).get('mode', 'focused')

        sources = []
        tools_used = []
        if os.getenv('JARVIS_AI_ENABLED') == '1':
            provider_sources = []
            provider = os.getenv('JARVIS_LLM_PROVIDER', 'ollama').strip().lower()
            if provider == 'ollama':
                provider_sources = [
                    {'id': d['id'], 'title': d['title'], 'excerpt': d['body']}
                    for d in matches
                ][:4]
                sources = [d['id'] for d in provider_sources]
            elif provider == 'openai' and os.getenv('JARVIS_RAG_EXTERNAL_ENABLED') == '1':
                provider_sources = [
                    {'id': d['id'], 'title': d['title'], 'excerpt': d['body'],
                     'visibility': d['visibility']}
                    for d in matches if d['visibility'] == 'staff'
                ][:4]
                sources = [d['id'] for d in provider_sources]
            try:
                from llm_provider import generate, ProviderFailure, ProviderNotConfigured
                tool_evidence = []
                if provider == 'openai' and os.getenv('JARVIS_TOOL_CALLING_ENABLED') == '1':
                    from conversation_tools import run_turn_tools
                    tool_result = run_turn_tools(
                        m, u, b.prompt, prior, provider_sources, provider,
                        os.getenv('OPENAI_MODEL', '').strip(),
                        __import__('credentials').secret('OPENAI_API_KEY').strip(),
                    )
                else:
                    tool_result = None
                if tool_result is not None:
                    answer, tool_evidence = tool_result
                    tools_used = sorted({item['tool'] for item in tool_evidence if item.get('tool')})
                    mode = 'openai; conversation history'
                    if tools_used:
                        mode += '; read-only tools: ' + ', '.join(tools_used)
                else:
                    answer = generate(b.prompt, prior, provider_sources)
                    mode = f'{provider}; local conversation history'
                if provider_sources:
                    mode += '; authorised staff excerpts supplied'
            except ProviderNotConfigured as error:
                raise HTTPException(503, str(error))
            except ProviderFailure:
                raise HTTPException(502, 'AI provider request failed')
        else:
            limit = 360 if style == 'executive' else 1200
            blocks = []
            for source in matches:
                excerpt = source['body'][:limit]
                if style == 'executive' and len(source['body']) > limit:
                    excerpt += '…'
                blocks.append(f"[{source['id']}] {source['title']}: {excerpt}")
            if not blocks:
                blocks = ['No matching authorised documents.']
            elif style == 'executive':
                blocks.insert(0, f'Executive summary. {len(matches)} authorised sources.')
            elif style == 'conversational':
                blocks.insert(0, 'Here is what I found in your authorised sources.')
            answer = '\n\n'.join(blocks)
            sources = [d['id'] for d in matches]
            mode = 'local contextual retrieval'

        # Recheck ownership before persisting; a conversation could have been deleted
        # while the external model request was in flight.
        with m.db() as c:
            owned(c, cid, u, writing=True)
            tid = c.execute(
                'INSERT INTO conversation_turns(conversation_id,prompt,answer,sources,created) '
                'VALUES(?,?,?,?,?)',
                (cid, b.prompt, answer, json.dumps(sources), m.now()),
            ).lastrowid
            m.audit(c, u['id'], 'conversation.turn', {
                'conversation_id': cid, 'turn_id': tid, 'source_ids': sources, 'mode': mode,
            })
        return {'id': tid, 'answer': answer, 'sources': sources, 'mode': mode,
                'tools_used': tools_used}, [answer]

    @m.app.post('/api/conversations/{cid}/turns')
    def turn(cid: int, b: Turn, u=Depends(m.perm('chat'))):
        return record_turn(cid, b, u)[0]

    @m.app.post('/api/conversations/{cid}/stream')
    def stream(cid: int, b: Turn, u=Depends(m.perm('chat'))):
        result, blocks = record_turn(cid, b, u, personal=True)

        def events():
            for index, block in enumerate(blocks):
                yield json.dumps({'type': 'text', 'text': ('\n\n' if index else '') + block}) + '\n'
            yield json.dumps({
                'type': 'done', 'id': result['id'], 'sources': result['sources'],
                'mode': result['mode'], 'tools_used': result['tools_used'],
            }) + '\n'

        return StreamingResponse(
            events(), media_type='application/x-ndjson',
            headers={'X-Accel-Buffering': 'no'},
        )

    @m.app.delete('/api/conversations/{cid}')
    def remove(cid: int, u=Depends(m.perm('chat'))):
        with m.db() as c:
            owned(c, cid, u, writing=True)
            c.execute('DELETE FROM conversations WHERE id=? AND owner=?', (cid, u['id']))
            m.audit(c, u['id'], 'conversation.deleted', {'id': cid})
        return {'deleted': True}
