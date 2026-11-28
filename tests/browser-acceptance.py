"""Disposable Chromium acceptance checks, with browser speech APIs simulated."""
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time

import httpx
from playwright.sync_api import expect, sync_playwright


SPEECH_FIXTURE = """
    window.fixtureSpoken = [];
    window.SpeechRecognition = class {
        start() {
            if (window.fixtureRecognitionFailure) this.onerror({error: 'not-allowed'});
            else this.onresult({results: [[{transcript: 'Tell me more'}]]});
            this.onend();
        }
    };
    window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
    Object.defineProperty(window, 'speechSynthesis', {
        value: {speak(utterance) { window.fixtureSpoken.push(utterance.text); }},
        configurable: true,
    });
"""


def login(page, email, password):
    page.get_by_label('Email').fill(email)
    page.get_by_label('Password').fill(password)
    page.get_by_role('button', name='Sign in').click()
    expect(page.get_by_role('button', name='Sign out')).to_be_visible()


def exercise(origin, password):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.add_init_script(SPEECH_FIXTURE)
        page.goto(origin)
        login(page, 'admin@test.invalid', password)

        page.get_by_role('button', name='Knowledge', exact=True).click()
        page.get_by_label('title', exact=True).fill('Orchid handbook')
        page.get_by_label('body', exact=True).fill('Water the orchid weekly.')
        page.get_by_label('visibility', exact=True).fill('staff')
        page.get_by_role('button', name='Save document').click()
        expect(page.get_by_text('Document saved as')).to_be_visible()
        page.get_by_label('prompt', exact=True).fill('orchid')
        page.get_by_role('button', name='Ask with sources').click()
        expect(page.get_by_role('heading', name='[1] Orchid handbook')).to_be_visible()

        page.get_by_role('button', name='Conversations', exact=True).click()
        page.get_by_label('title', exact=True).fill('Browser fixture')
        page.get_by_role('button', name='Create conversation').click()
        expect(page.get_by_role('heading', name='Browser fixture')).to_be_visible()
        page.get_by_label('prompt', exact=True).fill('Orchid')
        page.get_by_role('button', name='Send', exact=True).click()
        expect(page.get_by_text('Water the orchid weekly.', exact=False)).to_be_visible()
        page.get_by_role('button', name='Dictate prompt').click()
        expect(page.get_by_label('prompt', exact=True)).to_have_value('Tell me more')
        expect(page.get_by_role('heading', name='Tell me more')).to_have_count(0)
        page.get_by_role('button', name='Send', exact=True).click()
        expect(page.get_by_role('heading', name='Tell me more')).to_be_visible()
        page.get_by_role('button', name='Read response aloud').click()
        assert 'Water the orchid weekly.' in page.evaluate('window.fixtureSpoken[0]')
        page.evaluate('window.fixtureRecognitionFailure = true')
        page.get_by_role('button', name='Dictate prompt').click()
        expect(page.get_by_role('status')).to_contain_text('Speech recognition failed')

        page.get_by_role('button', name='Agent profiles').click()
        page.get_by_label('name', exact=True).fill('Browser agent')
        page.get_by_label('department', exact=True).select_option('devops')
        page.get_by_role('button', name='Create profile').click()
        expect(page.get_by_role('heading', name='Browser agent')).to_be_visible()
        page.evaluate('window.fixtureRecognitionFailure = false')
        pending_agent_calls = []
        page.on('request', lambda request: pending_agent_calls.append(request.url)
                if request.method == 'POST' and request.url.endswith('/tasks') else None)
        page.get_by_role('button', name='Dictate prompt').click()
        expect(page.get_by_label('prompt', exact=True)).to_have_value('Tell me more')
        assert pending_agent_calls == []
        page.get_by_role('button', name='Run model-directed task').click()
        expect(page.get_by_role('alert')).to_have_text('Integration disabled')
        assert len(pending_agent_calls) == 1
        page.get_by_role('button', name='Operations health', exact=True).click()
        expect(page.get_by_text('Overall status: ok')).to_be_visible()
        page.get_by_role('button', name='Refresh operations health').click()
        expect(page.get_by_text('backup · unconfigured')).to_be_visible()

        page.get_by_role('button', name='Sign out').click()
        expect(page.get_by_role('button', name='Sign in')).to_be_visible()
        login(page, 'employee@test.invalid', password)
        expect(page.get_by_role('button', name='Agent profiles')).to_have_count(0)
        expect(page.get_by_role('button', name='Workflow history')).to_have_count(0)
        expect(page.get_by_role('button', name='Operations health', exact=True)).to_have_count(0)
        browser.close()


def main():
    root = Path(__file__).resolve().parents[1]
    origin = 'http://127.0.0.1:8421'
    password = secrets.token_urlsafe(24)
    with tempfile.TemporaryDirectory() as temp:
        env = os.environ.copy()
        env.update(JARVIS_DB=str(Path(temp) / 'sandbox.db'), JARVIS_DATABASE_URL='',
                   JARVIS_AI_ENABLED='0', JARVIS_AGENT_MODEL_ENABLED='0', JARVIS_SECURE_COOKIE='0',
                   JARVIS_VECTOR_ENABLED='0', JARVIS_RAG_EXTERNAL_ENABLED='0')
        env['JARVIS_BROWSER_FIXTURE_PASSWORD'] = password
        subprocess.run([sys.executable, '-c', (
            'import app, os; p = os.environ["JARVIS_BROWSER_FIXTURE_PASSWORD"]; '
            'app.bootstrap("admin@test.invalid", p); app.bootstrap("employee@test.invalid", p, "employee")'
        )], cwd=root, env=env, check=True)
        env.pop('JARVIS_BROWSER_FIXTURE_PASSWORD')
        with subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app:app', '--host',
                               '127.0.0.1', '--port', '8421'], cwd=root, env=env) as server:
            try:
                for _ in range(40):
                    if server.poll() is not None:
                        raise RuntimeError('Disposable Jarvis exited')
                    try:
                        if httpx.get(origin + '/api/health', timeout=1).is_success:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.25)
                else:
                    raise RuntimeError('Disposable Jarvis did not start')
                exercise(origin, password)
            finally:
                server.terminate()
    print('Chromium acceptance checks passed.')


if __name__ == '__main__':
    main()
