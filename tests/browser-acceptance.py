"""Disposable Chromium acceptance checks, with browser speech APIs simulated."""
from datetime import datetime, timezone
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
    window.fixtureTranscript = 'Tell me more';
    window.fixtureCancelled = 0;
    window.fixtureWakeTranscriptOnce = false;
    window.fixtureVoiceTranscriptOnce = false;
    window.fixtureHoldSpeech = false;
    window.SpeechRecognition = class {
        start() {
            this.onsoundstart?.();
            if (window.fixtureRecognitionFailure) {
                this.onerror({error: 'not-allowed'});
                this.onend?.();
                return;
            }
            if (this.continuous) {
                if (window.fixtureWakeTranscriptOnce || window.fixtureVoiceTranscriptOnce) {
                    window.fixtureWakeTranscriptOnce = false;
                    window.fixtureVoiceTranscriptOnce = false;
                    const result = [{transcript: window.fixtureTranscript}];
                    result.isFinal = true;
                    this.onresult({resultIndex: 0, results: [result]});
                    this.onend?.();
                }
                return;
            }
            const result = [{transcript: window.fixtureTranscript}];
            result.isFinal = true;
            this.onresult({resultIndex: 0, results: [result]});
            this.onend?.();
        }
        abort() { this.onend?.(); }
        stop() { this.onend?.(); }
    };
    window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
    Object.defineProperty(window, 'speechSynthesis', {
        value: {
            speaking: false,
            paused: false,
            speak(utterance) {
                window.fixtureSpoken.push(utterance.text);
                this.speaking = true;
                utterance.onstart?.();
                if (!window.fixtureHoldSpeech) {
                    utterance.onend?.();
                    this.speaking = false;
                }
            },
            cancel() { window.fixtureCancelled++; this.speaking = false; this.paused = false; },
            pause() { this.paused = true; },
            resume() { this.paused = false; },
            getVoices() { return []; }
        },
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

        expect(page.get_by_role('button', name='N8n workflows', exact=True)).to_be_visible()
        page.get_by_role('button', name='N8n workflows', exact=True).click()
        expect(page.get_by_text('Could not read the live n8n workflow inventory.', exact=False)).to_be_visible()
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

        page.get_by_role('button', name='Assistant', exact=True).click()
        expect(page.get_by_role('heading', name='Personal command centre')).to_be_visible()
        page.set_viewport_size({'width': 390, 'height': 844})
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
        page.get_by_text('Voice and privacy preferences', exact=True).click()
        page.get_by_label('Assistant mode').select_option('executive')
        page.get_by_label('Speak replies as passages arrive').check()
        page.get_by_label('Daily briefing after 08:00 local time').check()
        page.get_by_role('button', name='Save preferences').click()
        expect(page.get_by_role('status')).to_have_text('Preferences saved')
        page.evaluate("window.fixtureTranscript = 'Hey Jarvis, orchard'; window.fixtureRecognitionFailure = false; window.fixtureWakeTranscriptOnce = true")
        page.get_by_role('button', name='Try “Hey Jarvis” in this tab').click()
        expect(page.get_by_label('Message', exact=True)).to_have_value('orchard')
        expect(page.locator('.assistant-transcript')).to_be_empty()
        page.get_by_label('Message', exact=True).fill('orchid')
        page.get_by_role('button', name='Send', exact=True).click()
        expect(page.get_by_text('Water the orchid weekly.', exact=False)).to_be_visible()
        assert any('Water the orchid weekly.' in spoken for spoken in page.evaluate('window.fixtureSpoken'))
        page.get_by_role('button', name='Interrupt', exact=True).click()
        expect(page.get_by_role('status')).to_have_text('Interrupted')
        assert page.evaluate('window.fixtureCancelled') > 0

        page.evaluate("window.fixtureTranscript = 'Tell me more'; window.fixtureVoiceTranscriptOnce = true; window.fixtureHoldSpeech = true")
        page.get_by_role('button', name='Start voice conversation').click()
        expect(page.get_by_text('Water the orchid weekly.', exact=False)).to_be_visible()
        assert any('Water the orchid weekly.' in spoken for spoken in page.evaluate('window.fixtureSpoken'))
        page.get_by_role('button', name='Pause speech').click()
        page.wait_for_function('window.speechSynthesis.paused', timeout=3000)
        page.get_by_role('button', name='Resume speech').click()
        page.wait_for_function('!window.speechSynthesis.paused', timeout=3000)
        page.get_by_role('button', name='Stop voice conversation').click()
        expect(page.get_by_role('status')).to_have_text('Voice conversation stopped')

        page.evaluate("""() => {
            const original = window.fetch;
            window.fixtureAbort = false;
            window.fetch = (url, options) => {
                if (!String(url).endsWith('/stream') || !String(options?.body).includes('Hold fixture')) {
                    return original(url, options);
                }
                return Promise.resolve(new Response(new ReadableStream({
                    start(controller) {
                        controller.enqueue(new TextEncoder().encode(
                            JSON.stringify({type: 'text', text: 'Partial fixture'}) + '\\n'));
                        options.signal.addEventListener('abort', () => {
                            window.fixtureAbort = true;
                            controller.error(new DOMException('Interrupted', 'AbortError'));
                        }, {once: true});
                    }
                })));
            };
        }""")
        page.get_by_label('Message', exact=True).fill('Hold fixture')
        page.get_by_role('button', name='Send', exact=True).click()
        expect(page.get_by_text('Partial fixture', exact=True)).to_be_visible()
        page.get_by_role('button', name='Interrupt', exact=True).click()
        assert page.evaluate('window.fixtureAbort')
        page.clock.set_fixed_time(datetime(2026, 11, 29, 9, tzinfo=timezone.utc))
        page.get_by_role('button', name='Enable spoken updates in this tab').click()
        expect(page.get_by_text('Executive briefing.', exact=False)).to_be_visible()
        assert any('Executive briefing.' in spoken for spoken in page.evaluate('window.fixtureSpoken'))
        page.evaluate("""() => {
            Object.defineProperty(navigator.mediaDevices, 'getDisplayMedia', { configurable: true, value() {
                const canvas = document.createElement('canvas');
                canvas.getContext('2d').fillRect(0, 0, 100, 100);
                const stream = canvas.captureStream(5);
                window.fixtureDisplayTrack = stream.getVideoTracks()[0];
                return Promise.resolve(stream);
            }});
        }""")
        page.get_by_role('button', name='Preview a screen').click()
        expect(page.get_by_text('Local screen preview only. No images are uploaded.')).to_be_visible()
        page.get_by_role('button', name='Stop screen preview').click()
        assert page.evaluate('window.fixtureDisplayTrack.readyState') == 'ended'
        expect(page.locator('video')).to_be_hidden()
        exercise_hosted_voice(page)
        page.set_viewport_size({'width': 1280, 'height': 720})

        page.get_by_role('button', name='Sign out').click()
        expect(page.get_by_role('button', name='Sign in')).to_be_visible()
        login(page, 'employee@test.invalid', password)
        expect(page.get_by_role('button', name='Agent profiles')).to_have_count(0)
        expect(page.get_by_role('button', name='Workflow history')).to_have_count(0)
        expect(page.get_by_role('button', name='N8n workflows', exact=True)).to_have_count(0)
        expect(page.get_by_role('button', name='Operations health', exact=True)).to_have_count(0)
        page.evaluate('navigator.serviceWorker.ready')
        assert page.evaluate("""async () => {
            const requests = await (await caches.open('davethan-jarvis-shell-v1')).keys();
            return requests.length > 0 && requests.every(request => !new URL(request.url).pathname.startsWith('/api/'));
        }""")
        page.context.set_offline(True)
        page.goto(origin)
        expect(page.get_by_role('heading', name='JARVIS is offline')).to_be_visible()
        browser.close()


def exercise_hosted_voice(page):
    mobile_navigation = page.get_by_role('button', name='Toggle navigation')
    if mobile_navigation.is_visible():
        mobile_navigation.click()
    page.get_by_role('button', name='Overview', exact=True).click()
    if mobile_navigation.is_visible():
        mobile_navigation.click()
    page.get_by_role('button', name='Assistant', exact=True).click()
    setup = page.locator('.assistant-setup')
    if setup.get_attribute('open') is None:
        page.get_by_text('Assistant setup', exact=True).click()
    expect(page.get_by_text('Hosted voice is ready')).to_be_visible()
    page.get_by_label('Allow approved company context in this call').check()
    page.evaluate("""() => {
        window.fixtureVoiceEvents = [];
        window.fixtureVoiceOutputs = [];
        window.fixtureInvoke = (name, args, id) => window.fixtureChannel.onmessage({
            data: JSON.stringify({type: 'response.done', response: {status: 'completed', output: [
                {type: 'function_call', name, arguments: JSON.stringify(args), call_id: id},
            ]}}),
        });
        window.fixtureTrackStopped = false;
        const track = {stop() { window.fixtureTrackStopped = true; }};
        Object.defineProperty(navigator.mediaDevices, 'getUserMedia', {value: async () => ({
            getTracks: () => [track], getAudioTracks: () => [track],
        })});
        window.RTCPeerConnection = class {
            addTrack() {}
            createDataChannel() {
                return window.fixtureChannel = {readyState: 'open',
                    send: data => {
                        const event = JSON.parse(data);
                        window.fixtureVoiceEvents.push(event.type);
                        if (event.item) window.fixtureVoiceOutputs.push(JSON.parse(event.item.output));
                    }};
            }
            async createOffer() { return {sdp: 'v=0\\r\\ns=Disposable browser fixture'}; }
            async setLocalDescription(offer) { this.localDescription = offer; }
            async setRemoteDescription() { window.fixtureChannel.onopen(); }
            close() {}
        };
    }""")
    page.get_by_label('Hosted voice', exact=True).select_option('cedar')
    page.get_by_role('button', name='Start hosted voice').click()
    expect(page.get_by_role('status')).to_have_text('Hosted microphone active')
    page.evaluate("""fixtureChannel.onmessage({data: '{"type":"output_audio_buffer.started"}'})""")
    expect(page.locator('.personal-assistant')).to_have_attribute('data-state', 'speaking')
    page.evaluate("""fixtureChannel.onmessage({data: '{"type":"input_audio_buffer.speech_started"}'})""")
    expect(page.get_by_role('status')).to_have_text('Hosted microphone active')
    page.get_by_role('button', name='Interrupt hosted reply').click()
    assert page.evaluate('window.fixtureVoiceEvents') == ['response.cancel', 'output_audio_buffer.clear']
    page.evaluate("fixtureInvoke('search_knowledge', {question: 'orchid'}, 'call_knowledge')")
    page.wait_for_function('() => fixtureVoiceOutputs.length === 1')
    assert 'Water the orchid weekly' in page.evaluate('fixtureVoiceOutputs[0].data.sources[0].excerpt')
    expect(page.get_by_role('list', name='Hosted voice sources')).to_contain_text('Orchid handbook')
    page.evaluate("fixtureInvoke('request_desktop', {action: 'notepad'}, 'call_desktop')")
    expect(page.get_by_text('Send Windows request for separate local confirmation')).to_be_visible()
    assert page.evaluate("fetch('/api/assistant/desktop').then(response => response.json())") == []
    page.get_by_role('button', name='Confirm voice request').click()
    expect(page.get_by_text('Request submitted. Reference', exact=False)).to_be_visible()
    assert page.evaluate("fetch('/api/assistant/desktop').then(response => response.json())")[0]['action'] == 'notepad'
    assert page.evaluate('fixtureVoiceOutputs[1].status') == 'confirmation_required'
    with page.expect_response('**/api/assistant/hosted-voice/close'):
        page.get_by_role('button', name='Stop hosted voice').click()
    assert page.evaluate('window.fixtureTrackStopped')
    page.get_by_role('button', name='Finish setup').click()
    expect(page.get_by_text('Hosted voice is ready')).to_be_hidden()


def main():
    root = Path(__file__).resolve().parents[1]
    origin = 'http://127.0.0.1:8421'
    password = secrets.token_urlsafe(24)
    with tempfile.TemporaryDirectory() as temp:
        env = os.environ.copy()
        env.update(JARVIS_DB=str(Path(temp) / 'sandbox.db'), JARVIS_DATABASE_URL='',
                   JARVIS_AI_ENABLED='0', JARVIS_AGENT_MODEL_ENABLED='0', JARVIS_SECURE_COOKIE='0',
                   JARVIS_VECTOR_ENABLED='0', JARVIS_RAG_EXTERNAL_ENABLED='0',
                   JARVIS_HOSTED_VOICE_ENABLED='1', JARVIS_VOICE_ENTERPRISE_ENABLED='1',
                   JARVIS_DESKTOP_ENABLED='1', OPENAI_API_KEY='disposable-browser-fixture')
        env['JARVIS_BROWSER_FIXTURE_PASSWORD'] = password
        subprocess.run([sys.executable, '-c', (
            'import app, os; p = os.environ["JARVIS_BROWSER_FIXTURE_PASSWORD"]; '
            'app.bootstrap("admin@test.invalid", p); app.bootstrap("employee@test.invalid", p, "employee")'
        )], cwd=root, env=env, check=True)
        env.pop('JARVIS_BROWSER_FIXTURE_PASSWORD')
        fixture = (
            'import app, hosted_voice, uvicorn; '
            'hosted_voice.provider_offer = lambda *args: ("rtc_browser_fixture", "mock answer"); '
            'hosted_voice.hangup = lambda *args: True; '
            'uvicorn.run(app.app, host="127.0.0.1", port=8421)'
        )
        with subprocess.Popen([sys.executable, '-c', fixture], cwd=root, env=env) as server:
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
