from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import time

import pytest

from test_app import clients
from windows_companion import allowed_origin, confirm_and_run
import windows_companion


def test_stream_uses_saved_personality_with_citations(clients):
    admin, employee = clients
    text = 'Water every week. ' * 80
    doc = admin.post('/api/documents', json={'title': 'Orchid guide', 'body': text, 'visibility': 'staff'}).json()['id']
    employee.put('/api/assistant/preferences', json={'mode': 'executive'})
    cid = employee.post('/api/conversations', json={'title': 'Executive'}).json()['id']
    with employee.stream('POST', f'/api/conversations/{cid}/stream', json={'prompt': 'orchid'}) as response:
        events = [json.loads(line) for line in response.iter_lines()]
    assert events[0]['text'].startswith('Executive summary.')
    assert len(events[0]['text']) < len(text)
    assert events[-1]['sources'] == [doc]


def test_stream_preserves_owner_scope_and_existing_history(clients):
    admin, employee = clients
    admin.post('/api/documents', json={'title': 'Orchid guide', 'body': 'Water weekly.', 'visibility': 'staff'})
    admin.post('/api/documents', json={'title': 'Orchid secret', 'body': 'restricted', 'visibility': 'admin'})
    cid = employee.post('/api/conversations', json={'title': 'Voice session'}).json()['id']
    path = f'/api/conversations/{cid}/stream'
    assert admin.post(path, json={'prompt': 'orchid'}).status_code == 404
    with employee.stream('POST', path, json={'prompt': 'orchid'}) as response:
        assert response.headers['content-type'].startswith('application/x-ndjson')
        assert response.headers['x-accel-buffering'] == 'no'
        text, done = [json.loads(line) for line in response.iter_lines()]
    assert 'Water weekly.' in text['text'] and 'restricted' not in text['text']
    assert done['type'] == 'done'
    history = employee.get(f'/api/conversations/{cid}').json()
    assert history[0]['id'] == done['id'] and history[0]['answer'] == text['text']


def test_preferences_and_screen_metadata_are_scoped(clients):
    admin, employee = clients
    assert admin.put('/api/assistant/preferences', json={'mode': 'executive', 'daily_briefing': True}).status_code == 200
    assert employee.get('/api/assistant/preferences').json()['mode'] == 'focused'
    assert employee.post('/api/assistant/screen-events', json={'event': 'started', 'pixels': 'rejected'}).status_code == 422
    for event in ('started', 'stopped'):
        assert employee.post('/api/assistant/screen-events', json={'event': event}).status_code == 204
    records = [row for row in admin.get('/api/audit').json() if row['event'].startswith('assistant.screen_')]
    assert len(records) == 2
    assert all(json.loads(row['details']) == {'scope': 'local_preview'} for row in records)


def test_desktop_consent_claim_and_replay_protection(clients, monkeypatch):
    admin, employee = clients
    path = '/api/assistant/desktop'
    monkeypatch.delenv('JARVIS_DESKTOP_ENABLED', raising=False)
    assert admin.post(path, json={'action': 'calculator'}).status_code == 503
    monkeypatch.setenv('JARVIS_DESKTOP_ENABLED', '1')
    assert employee.post(path, json={'action': 'powershell', 'command': 'whoami'}).status_code == 422
    request = employee.post(path, json={'action': 'calculator'}).json()
    assert admin.get(path).json() == []
    assert admin.post(f"{path}/{request['id']}/claim").status_code == 404
    launches = []
    assert confirm_and_run(employee, request, lambda label: True, launches.append) == 'launched'
    assert launches == ['calculator']
    assert employee.post(f"{path}/{request['id']}/claim").status_code == 404
    rejected = employee.post(path, json={'action': 'windows_settings'}).json()
    assert confirm_and_run(employee, rejected, lambda label: False, launches.append) == 'declined'
    assert launches == ['calculator']
    audit = [row['event'] for row in admin.get('/api/audit').json()]
    assert {'desktop.claimed', 'desktop.client_reported', 'desktop.declined'} <= set(audit)


def test_desktop_only_one_concurrent_claim(clients, monkeypatch):
    admin, _ = clients
    monkeypatch.setenv('JARVIS_DESKTOP_ENABLED', '1')
    root = '/api/assistant/desktop'
    request = admin.post(root, json={'action': 'calculator'}).json()
    path = f"{root}/{request['id']}"
    with ThreadPoolExecutor(2) as executor:
        responses = list(executor.map(lambda _: admin.post(path + '/claim'), range(2)))
    assert sorted(response.status_code for response in responses) == [200, 404]
    claim = next(response.json()['claim'] for response in responses if response.status_code == 200)
    result = {'claim': claim, 'result': 'failed'}
    assert admin.post(path + '/result', json=result).status_code == 200
    assert admin.post(path + '/result', json=result).status_code == 404


def test_expired_desktop_requests_cannot_launch(clients, monkeypatch):
    admin, _ = clients
    monkeypatch.setenv('JARVIS_DESKTOP_ENABLED', '1')
    path = '/api/assistant/desktop'
    request = admin.post(path, json={'action': 'calculator'}).json()
    monkeypatch.setattr(time, 'time', lambda: request['expires'] + 1)
    assert admin.get(path).json() == []
    assert admin.post(f"{path}/{request['id']}/claim").status_code == 404


def test_local_launcher_maps_only_fixed_windows_targets(monkeypatch):
    from types import SimpleNamespace

    started = []
    monkeypatch.setattr(windows_companion.sys, 'platform', 'win32')

    def system_directory(buffer, size):
        buffer.value = str(Path('fixture') / 'system')
        return len(buffer.value)

    kernel = SimpleNamespace(GetSystemDirectoryW=system_directory)
    monkeypatch.setattr(windows_companion.ctypes, 'windll', SimpleNamespace(kernel32=kernel), raising=False)
    monkeypatch.setattr(windows_companion.os, 'startfile', started.append, raising=False)
    monkeypatch.setattr(windows_companion.subprocess, 'Popen',
                        lambda command, shell: started.append((command, shell)))
    windows_companion.launch_local('calculator')
    windows_companion.launch_local('windows_settings')
    windows_companion.launch_local('notepad')
    windows_companion.launch_local('display_settings')
    with pytest.raises(RuntimeError):
        windows_companion.launch_local('arbitrary')
    assert started == [
        ([str(Path('fixture') / 'system' / 'calc.exe')], False), 'ms-settings:',
        ([str(Path('fixture') / 'system' / 'notepad.exe')], False), 'ms-settings:display',
    ]


def test_windows_companion_rejects_unapproved_origins():
    for url in ('http://staging.test.invalid', 'https://elsewhere.test.invalid', 'https://staging.test.invalid:8443'):
        with pytest.raises(ValueError):
            allowed_origin(url, 'staging.test.invalid')


def test_screen_ocr_requires_flags_and_keeps_frames_out_of_history(clients, monkeypatch):
    admin, employee = clients
    path = '/api/assistant/screen-text'
    body = {'png_base64': 'Zml4dHVyZQ=='}
    monkeypatch.delenv('JARVIS_SCREEN_OCR_ENABLED', raising=False)
    assert employee.post(path, json=body).status_code == 503
    monkeypatch.setenv('JARVIS_SCREEN_OCR_ENABLED', '1')
    monkeypatch.setenv('JARVIS_DOCUMENT_OCR_ENABLED', '1')
    monkeypatch.setattr('knowledge_import.parse_binary', lambda *args: 'Synthetic screen text')
    assert employee.get('/api/assistant/capabilities').json()['screen_ocr'] is True
    assert employee.post(path, json=body).json() == {'text': 'Synthetic screen text'}
    assert employee.post(path, json=body).status_code == 429
    assert employee.get('/api/conversations').json() == []
    logs = admin.get('/api/audit').text
    assert 'assistant.screen_text_requested' in logs
    assert body['png_base64'] not in logs and 'Synthetic screen text' not in logs


def test_assistant_inbox_respects_roles_and_desktop_scope(clients, monkeypatch):
    admin, employee = clients
    monkeypatch.setenv('JARVIS_DESKTOP_ENABLED', '1')
    desktop = employee.post('/api/assistant/desktop', json={'action': 'notepad'})
    assert desktop.status_code == 201
    approval = employee.post('/api/approvals', json={'action': 'record.change', 'payload': {}})
    assert approval.status_code == 200
    path = '/api/assistant/inbox'
    assert employee.get(path).json() == {'pending_approvals': None, 'desktop_requests': 1}
    assert admin.get(path).json() == {'pending_approvals': 1, 'desktop_requests': 0}



def test_local_ai_turn_reports_provider_and_persists_authorised_sources(clients, monkeypatch):
    import llm_provider

    admin, employee = clients
    monkeypatch.setenv('JARVIS_AI_ENABLED', '1')
    monkeypatch.delenv('JARVIS_LLM_PROVIDER', raising=False)
    monkeypatch.setattr(
        llm_provider, 'generate',
        lambda prompt, history, sources: 'Local model answer grounded in the guide.',
    )
    doc = admin.post(
        '/api/documents',
        json={'title': 'Orchid guide', 'body': 'Water weekly.', 'visibility': 'staff'},
    ).json()['id']
    cid = employee.post('/api/conversations', json={'title': 'Local AI'}).json()['id']

    response = employee.post(
        f'/api/conversations/{cid}/turns', json={'prompt': 'How do I care for an orchid?'},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload['answer'] == 'Local model answer grounded in the guide.'
    assert payload['mode'] == 'ollama; local conversation history; authorised staff excerpts supplied'
    assert payload['sources'] == [doc]

    history = employee.get(f'/api/conversations/{cid}').json()
    assert history[0]['answer'] == payload['answer']
    # History deliberately omits source IDs after checking current access; the turn response
    # and audit record retain the authorised source references.
    assert 'sources' not in history[0]
