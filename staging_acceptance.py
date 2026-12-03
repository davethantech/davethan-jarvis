"""Run explicit acceptance checks against approved isolated staging hosts."""
import argparse
import json
import os
import secrets
import ssl
import time
from urllib.parse import urlsplit

import httpx

from credentials import secret


def origin(url, hostname):
    endpoint = urlsplit(url)
    if (endpoint.scheme != 'https' or endpoint.hostname != hostname or endpoint.port not in {None, 443}
        or endpoint.username or endpoint.password or endpoint.query or endpoint.fragment
        or endpoint.path not in {'', '/'}):
        raise ValueError('Expected the explicitly configured HTTPS staging origin')
    return url.rstrip('/')


def require(condition, check):
    if not condition:
        raise RuntimeError(f'Acceptance failed: {check}')
    print('PASS ' + check)


def run(jarvis, n8n, verify, full=False, providers=(), personal=False, enterprise_voice=False):
    with httpx.Client(verify=verify, timeout=10, trust_env=False, follow_redirects=False) as client:
        def get(path):
            response = client.get(jarvis + path)
            response.raise_for_status()
            return response.json()

        require(get('/api/health')['status'] == 'ok', 'Jarvis HTTPS and database health')
        require(client.get(n8n + '/healthz/readiness').is_success, 'n8n HTTPS readiness')
        if not full and not personal and not enterprise_voice:
            return
        logged = client.post(jarvis + '/api/login', json={
            'email': secret('JARVIS_ACCEPTANCE_EMAIL'), 'password': secret('JARVIS_ACCEPTANCE_PASSWORD'),
        })
        logged.raise_for_status()
        csrf = {'X-CSRF-Token': logged.json()['csrf']}
        require(get('/api/me')['role'] == 'admin', 'Dedicated administrator session')
        if enterprise_voice:
            capability = get('/api/assistant/hosted-voice')
            require(capability.get('enabled') is True and capability.get('enterprise') is True,
                    'Enterprise hosted voice configuration')
        if personal or enterprise_voice:
            require(get('/manifest.webmanifest')['display'] == 'standalone', 'Installable assistant manifest')
            require('mode' in get('/api/assistant/preferences'), 'Authenticated assistant preferences')
            require(type(get('/api/assistant/hosted-voice').get('enabled')) is bool, 'Hosted voice readiness')
            require(type(get('/api/assistant/inbox').get('desktop_requests')) is int, 'Assistant notifications')
            conversation = client.post(jarvis + '/api/conversations', headers=csrf, json={'title': 'Synthetic voice smoke'})
            conversation.raise_for_status()
            path = jarvis + f"/api/conversations/{conversation.json()['id']}"
            try:
                with client.stream('POST', path + '/stream', headers=csrf, json={'prompt': 'Synthetic voice smoke'}) as stream:
                    stream.raise_for_status()
                    types = [json.loads(line)['type'] for line in stream.iter_lines()]
                require(types and types[0] == 'text' and types[-1] == 'done', 'Authenticated conversation stream')
            finally:
                client.delete(path, headers=csrf).raise_for_status()
        if not full:
            return
        for provider in providers:
            get({'github': '/api/github/activity', 'mail': '/api/mail/preview'}[provider])
            require(True, provider + ' read-only provider check')
        event = {'event_id': 'acceptance.' + secrets.token_hex(12), 'asset': 'Synthetic staging fixture',
                 'http_status': 204}
        authorization = {'Authorization': 'Bearer ' + secret('JARVIS_COLLECTOR_N8N_TOKEN')}
        workflow = n8n + '/webhook/jarvis-wf03'
        sent = client.post(workflow, headers=authorization, json=event)
        sent.raise_for_status()
        repeat = client.post(workflow, headers=authorization, json=event)
        repeat.raise_for_status()
        result = repeat.json()
        result = result[0] if isinstance(result, list) else result
        require(result['status'] == 'already_processed', 'Authenticated workflow and replay protection')
        profile = int(os.environ['JARVIS_ACCEPTANCE_AGENT_PROFILE'])
        job = client.post(jarvis + f'/api/agent-profiles/{profile}/jobs', headers=csrf,
                          json={'prompt': 'Synthetic acceptance check. Finish without tools.'})
        job.raise_for_status()
        for _ in range(45):
            state = get(f"/api/agent-jobs/{job.json()['id']}")['status']
            if state not in {'queued', 'running'}:
                break
            time.sleep(2)
        require(state == 'completed', 'Supervised staging agent and configured model')
        require(get('/api/audit/integrity')['status'] == 'verified', 'Audit signature continuity')
        services = get('/api/operations/queue-health')['services']
        for name in ('archive', 'backup', 'recovery'):
            require(services.get(name, {}).get('status') == 'ok', name + ' verification marker')


def main():
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument('--full', action='store_true')
    options.add_argument('--personal', action='store_true', help='Check authenticated assistant streaming')
    options.add_argument('--enterprise-voice', action='store_true', help='Require enterprise hosted voice readiness')
    options.add_argument('--provider', choices=['github', 'mail'], action='append', default=[])
    args = options.parse_args()
    if os.getenv('JARVIS_STAGING_CONFIRM') != 'isolated':
        options.error('Confirm isolated staging with JARVIS_STAGING_CONFIRM=isolated')
    jarvis = origin(os.environ['JARVIS_ACCEPTANCE_URL'], os.environ['JARVIS_ACCEPTANCE_HOST'])
    n8n = origin(os.environ['JARVIS_ACCEPTANCE_N8N_URL'], os.environ['JARVIS_ACCEPTANCE_N8N_HOST'])
    if jarvis == n8n:
        options.error('Use independent Jarvis and n8n origins')
    ca = os.getenv('JARVIS_ACCEPTANCE_CA_FILE')
    try:
        run(jarvis, n8n, ssl.create_default_context(cafile=ca) if ca else True,
            args.full, args.provider, args.personal, args.enterprise_voice)
    except httpx.HTTPError as error:
        kind = type(error).__name__
        raise SystemExit(f'Acceptance stopped at an HTTP check ({kind}).') from None


if __name__ == '__main__':
    main()
