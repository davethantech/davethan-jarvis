"""Owner-scoped preferences and a short-lived desktop consent queue."""
import json
import os
import secrets
import time
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field


class Preferences(BaseModel):
    model_config = ConfigDict(extra='forbid')
    mode: Literal['focused', 'executive', 'conversational'] = 'focused'
    voice: str = Field(default='', max_length=200)
    speech_rate: float = Field(default=1, ge=0.7, le=1.4)
    speak_replies: bool = False
    daily_briefing: bool = False
    speak_alerts: bool = False


class DesktopRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action: Literal['calculator', 'windows_settings', 'notepad', 'display_settings']


class Settlement(BaseModel):
    model_config = ConfigDict(extra='forbid')
    claim: str = Field(min_length=40, max_length=50, pattern=r'^[A-Za-z0-9_-]+$')
    result: Literal['launched', 'failed']


class ScreenEvent(BaseModel):
    model_config = ConfigDict(extra='forbid')
    event: Literal['started', 'stopped']


class ScreenImage(BaseModel):
    model_config = ConfigDict(extra='forbid')
    png_base64: str = Field(min_length=4, max_length=160000)


def desktop_enabled():
    if os.getenv('JARVIS_DESKTOP_ENABLED') != '1':
        raise HTTPException(503, 'Desktop companion is disabled')


def install(m):
    @m.app.get('/api/assistant/capabilities')
    def capabilities(user=Depends(m.perm('chat'))):
        return {'desktop': os.getenv('JARVIS_DESKTOP_ENABLED') == '1',
                'screen_ocr': os.getenv('JARVIS_SCREEN_OCR_ENABLED') == '1' and
                              os.getenv('JARVIS_DOCUMENT_OCR_ENABLED') == '1'}

    @m.app.get('/api/assistant/inbox')
    def inbox(user=Depends(m.perm('chat'))):
        approvals = m.dashboard(user)['pending_approvals']
        desktop = 0
        if os.getenv('JARVIS_DESKTOP_ENABLED') == '1':
            with m.db() as db:
                desktop = db.execute("""SELECT count(*) FROM desktop_requests
                    WHERE owner=? AND status='pending' AND expires>?""",
                    (user['id'], int(time.time()))).fetchone()[0]
        return {'pending_approvals': approvals, 'desktop_requests': desktop}

    @m.app.get('/api/assistant/preferences')
    def preferences(user=Depends(m.perm('chat'))):
        with m.db() as db:
            row = db.execute('SELECT preferences FROM assistant_preferences WHERE owner=?', (user['id'],)).fetchone()
        return Preferences.model_validate_json(row['preferences']) if row else Preferences()

    @m.app.put('/api/assistant/preferences')
    def save(preferences: Preferences, user=Depends(m.perm('chat'))):
        with m.db() as db:
            db.execute('''INSERT INTO assistant_preferences(owner,preferences) VALUES(?,?)
                ON CONFLICT(owner) DO UPDATE SET preferences=excluded.preferences''',
                (user['id'], preferences.model_dump_json()))
            m.audit(db, user['id'], 'assistant.preferences_updated', {'mode': preferences.mode})
        return preferences

    @m.app.post('/api/assistant/screen-events', status_code=204)
    def screen(event: ScreenEvent, user=Depends(m.perm('chat'))):
        with m.db() as db:
            m.audit(db, user['id'], 'assistant.screen_' + event.event, {'scope':'local_preview'})

    @m.app.post('/api/assistant/screen-text')
    def screen_text(image: ScreenImage, user=Depends(m.perm('chat'))):
        if os.getenv('JARVIS_SCREEN_OCR_ENABLED') != '1' or os.getenv('JARVIS_DOCUMENT_OCR_ENABLED') != '1':
            raise HTTPException(503, 'Screen text extraction is disabled')
        from knowledge_import import KnowledgeFile, decode

        now = int(time.time())
        with m.db() as db:
            allowed = db.execute('''INSERT INTO assistant_screen_limits(owner,next_at) VALUES(?,?)
                ON CONFLICT(owner) DO UPDATE SET next_at=excluded.next_at
                WHERE assistant_screen_limits.next_at<=?''', (user['id'], now + 60, now))
            if allowed.rowcount != 1:
                raise HTTPException(429, 'Wait one minute between screen text requests')
            m.audit(db, user['id'], 'assistant.screen_text_requested', {'scope':'one_frame'})
        _, text, _ = decode(KnowledgeFile(filename='screen.png', content_base64=image.png_base64))
        return {'text': text[:4000]}

    @m.app.post('/api/assistant/desktop', dependencies=[Depends(desktop_enabled)], status_code=201)
    def request_action(action: DesktopRequest, user=Depends(m.perm('chat'))):
        expires = int(time.time()) + 120
        with m.db() as db:
            if getattr(db, 'dialect', '') == 'postgresql':
                db.execute('SELECT id FROM users WHERE id=? FOR UPDATE', (user['id'],)).fetchone()
            else:
                db.execute('BEGIN IMMEDIATE')
            pending = db.execute("""SELECT count(*) FROM desktop_requests
                WHERE owner=? AND status='pending' AND expires>?""", (user['id'], int(time.time()))).fetchone()[0]
            if pending >= 5:
                raise HTTPException(429, 'Too many pending desktop requests')
            id = db.execute("""INSERT INTO desktop_requests(owner,action,status,expires)
                VALUES(?,?,'pending',?)""", (user['id'], action.action, expires)).lastrowid
            m.audit(db, user['id'], 'desktop.requested', {'id': id, 'action': action.action})
        return {'id': id, 'expires': expires, 'action': action.action}

    @m.app.get('/api/assistant/desktop', dependencies=[Depends(desktop_enabled)])
    def requests(user=Depends(m.perm('chat'))):
        with m.db() as db:
            return [dict(row) for row in db.execute("""SELECT id,action,expires FROM desktop_requests
                WHERE owner=? AND status='pending' AND expires>? ORDER BY id LIMIT 5""",
                (user['id'], int(time.time())))]

    @m.app.post('/api/assistant/desktop/{id}/decline', dependencies=[Depends(desktop_enabled)])
    def decline(id: int, user=Depends(m.perm('chat'))):
        with m.db() as db:
            row = db.execute("""UPDATE desktop_requests SET status='declined'
                WHERE id=? AND owner=? AND expires>? AND status='pending' RETURNING action""",
                (id, user['id'], int(time.time()))).fetchone()
            if not row:
                raise HTTPException(404, 'Pending action unavailable')
            m.audit(db, user['id'], 'desktop.declined', {'id': id, 'action': row['action']})
        return {'status': 'declined'}

    @m.app.post('/api/assistant/desktop/{id}/claim', dependencies=[Depends(desktop_enabled)])
    def claim(id: int, user=Depends(m.perm('chat'))):
        code = secrets.token_urlsafe(32)
        with m.db() as db:
            row = db.execute("""UPDATE desktop_requests SET status='claimed',claim_hash=?
                WHERE id=? AND owner=? AND expires>? AND status='pending' RETURNING action""",
                (m.digest(code), id, user['id'], int(time.time()))).fetchone()
            if not row:
                raise HTTPException(404, 'Pending action unavailable')
            m.audit(db, user['id'], 'desktop.claimed', {'id': id, 'action': row['action']})
        return {'claim': code, 'action': row['action']}

    @m.app.post('/api/assistant/desktop/{id}/result', dependencies=[Depends(desktop_enabled)])
    def report(id: int, result: Settlement, user=Depends(m.perm('chat'))):
        with m.db() as db:
            row = db.execute("""UPDATE desktop_requests SET status=?,claim_hash=NULL
                WHERE id=? AND owner=? AND status='claimed' AND claim_hash=? RETURNING action""",
                ('reported_' + result.result, id, user['id'], m.digest(result.claim))).fetchone()
            if not row:
                raise HTTPException(404, 'Desktop claim unavailable')
            m.audit(db, user['id'], 'desktop.client_reported', {
                'id': id, 'action': row['action'], 'result': result.result,
            })
        return {'status': 'reported'}

    m.voice_services['desktop'] = request_action
