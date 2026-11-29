"""Interactive, allowlisted Windows companion for an approved staging origin."""
import argparse
import ctypes
from getpass import getpass
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit

import httpx


ACTIONS = {
    'calculator': 'Open Calculator',
    'windows_settings': 'Open Windows Settings',
    'notepad': 'Open Notepad',
    'display_settings': 'Open Display Settings',
}
SYSTEM_PROGRAMS = {'calculator': 'calc.exe', 'notepad': 'notepad.exe'}
SETTINGS_PAGES = {'windows_settings': 'ms-settings:', 'display_settings': 'ms-settings:display'}


def allowed_origin(value, host):
    url = urlsplit(value)
    if (url.scheme != 'https' or url.hostname != host or url.port not in {443, None}
        or url.username or url.password or url.query or url.fragment or url.path not in {'', '/'}):
        raise ValueError('Use the approved HTTPS staging origin and matching hostname')
    return value.rstrip('/')


def launch_local(action):
    if sys.platform != 'win32' or action not in ACTIONS:
        raise RuntimeError('Unsupported local action')
    if action in SETTINGS_PAGES:
        os.startfile(SETTINGS_PAGES[action])
        return
    buffer = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetSystemDirectoryW(buffer, len(buffer))
    if not size or size >= len(buffer):
        raise OSError('Windows system directory unavailable')
    subprocess.Popen([str(Path(buffer.value) / SYSTEM_PROGRAMS[action])], shell=False)


def confirm_and_run(client, request, approve, launch=launch_local):
    action = request['action']
    request_id = request['id']
    if action not in ACTIONS or type(request_id) is not int or request_id < 1:
        raise ValueError('Action is outside the local allowlist')
    path = f'/api/assistant/desktop/{request_id}'
    if not approve(ACTIONS[action]):
        client.post(path + '/decline').raise_for_status()
        return 'declined'
    claimed = client.post(path + '/claim')
    claimed.raise_for_status()
    payload = claimed.json()
    if payload['action'] != action:
        raise ValueError('The claimed action differs from local consent')
    result = 'launched'
    try:
        launch(action)
    except (OSError, RuntimeError):
        result = 'failed'
    # A failed report is not retried as a new launch. The server will retain the claim.
    client.post(path + '/result', json={'claim': payload['claim'], 'result': result}).raise_for_status()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin', required=True)
    parser.add_argument('--host', required=True)
    args = parser.parse_args()
    if sys.platform != 'win32':
        parser.error('The interactive companion requires Windows')
    server = allowed_origin(args.origin, args.host)
    print('Staging origin: ' + server)
    try:
        with httpx.Client(base_url=server, timeout=8, trust_env=False, follow_redirects=False) as client:
            login = client.post('/api/login', json={'email': input('Email: '), 'password': getpass()})
            login.raise_for_status()
            client.headers['X-CSRF-Token'] = login.json()['csrf']
            try:
                response = client.get('/api/assistant/desktop')
                response.raise_for_status()
                requests = {request['id']: request for request in response.json() if request['action'] in ACTIONS}
                if not requests:
                    print('No pending desktop actions.')
                    return
                for id, request in requests.items():
                    print(f"{id}  {ACTIONS[request['action']]}")
                selection = input('Request ID, or Enter to exit: ').strip()
                if selection:
                    request = requests.get(int(selection))
                    if not request:
                        raise ValueError('Unknown action ID')
                    result = confirm_and_run(
                        client, request, lambda label: input(f'{label} on this computer? [y/N] ').lower() == 'y',
                    )
                    print(f'Desktop action {result}.')
            finally:
                client.post('/api/logout')
    except (httpx.HTTPError, ValueError, KeyError) as error:
        raise SystemExit('Companion stopped: ' + type(error).__name__) from None


if __name__ == '__main__':
    main()
