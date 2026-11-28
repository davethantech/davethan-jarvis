"""Read approved staging sources and normalize their events for n8n."""
import argparse
from datetime import datetime, timezone
import hashlib
import socket
import ssl
import time
from urllib.parse import urlsplit

import httpx

from github_activity import activity, failed_runs
from integrations import config, enabled, mail_preview


def normalized(source):
    if source == 'github-ci':
        repo, runs = failed_runs()
        return 'wf06', [{
            'event_id': hashlib.sha256(f'{repo}:{id}:{attempt}'.encode()).hexdigest(),
            'asset': repo[:120], 'outcome': 'failure',
        } for id, attempt in runs]
    if source in {'website', 'tls'}:
        target, host = config('JARVIS_COLLECTOR_MONITOR_URL', 'JARVIS_COLLECTOR_MONITOR_HOST')
        location = urlsplit(target)
        if (location.scheme != 'https' or location.hostname != host or len(host) > 120 or location.username
            or location.password or location.port not in {None, 443} or location.query or location.fragment):
            raise ValueError('Configure an approved HTTPS monitor target')
        stamp = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M')
        if source == 'website':
            try:
                with httpx.Client(timeout=5, trust_env=False, follow_redirects=False) as client:
                    with client.stream('GET', target) as response:
                        value = response.status_code
            except httpx.HTTPError:
                value = None
            fields = {'http_status': value}
        else:
            context = ssl.create_default_context()
            with socket.create_connection((host, 443), timeout=5) as connection:
                with context.wrap_socket(connection, server_hostname=host) as secured:
                    expires = ssl.cert_time_to_seconds(secured.getpeercert()['notAfter'])
            fields = {'days_remaining': int((expires - datetime.now(timezone.utc).timestamp()) // 86400)}
        event_id = hashlib.sha256(f'{host}:{stamp}:{fields}'.encode()).hexdigest()
        return ('wf03' if source == 'website' else 'wf04'), [{'event_id': event_id, 'asset': host, **fields}]
    if source == 'github':
        result = activity()
        if result['commits_truncated'] or result['pull_requests_incomplete']:
            raise ValueError('GitHub activity response is incomplete')
        # The rolling window can change during a day. Dedupe identical daily snapshots.
        day = datetime.now(timezone.utc).date().isoformat()
        key = hashlib.sha256(f"{day}:{result['repository']}:{result['commits']}:{result['pull_requests']}".encode()).hexdigest()
        return 'wf05', [{
            'event_id': key, 'asset': result['repository'][:120], 'commits': result['commits'],
            'pull_requests': result['pull_requests'],
        }]
    mailbox, = config('JARVIS_COLLECTOR_MAILBOX_ID')
    rows = mail_preview()
    return 'wf07', [{
        'event_id': hashlib.sha256(f"{mailbox}:{row['uid']}:{row['date']}".encode()).hexdigest(),
        'asset': 'Staging mailbox', 'subject': row['subject'],
    } for row in rows if row['subject']]


def collect(source, source_file=False):
    enabled('JARVIS_COLLECTORS_ENABLED')
    base, host, token = config('JARVIS_COLLECTOR_N8N_URL', 'JARVIS_COLLECTOR_N8N_HOST',
                               'JARVIS_COLLECTOR_N8N_TOKEN')
    url = urlsplit(base)
    if (url.scheme != 'https' or url.hostname != host or url.username or url.password
        or url.query or url.fragment or url.path not in {'', '/'}
        or len(token) < 24 or not token.isascii()):
        raise ValueError('Configure an approved staging n8n endpoint and event credential')
    if source_file:
        from event_sources import load, pull
        workflow, events = pull(load(source))
    else:
        workflow, events = normalized(source)
    with httpx.Client(timeout=10, trust_env=False, follow_redirects=False) as client:
        for event in events:
            for attempt in range(3):
                try:
                    response = client.post(base.rstrip('/') + '/webhook/jarvis-' + workflow,
                                           headers={'Authorization': 'Bearer ' + token}, json=event)
                    response.raise_for_status()
                    break
                except httpx.HTTPStatusError as error:
                    if attempt == 2 or error.response.status_code not in {429, 500, 502, 503, 504}:
                        raise
                except httpx.TransportError:
                    if attempt == 2:
                        raise
                time.sleep(2**attempt)
    return len(events)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source')
    parser.add_argument('--provider-file', action='store_true')
    options = parser.parse_args()
    if not options.provider_file and options.source not in {'github', 'github-ci', 'mail', 'website', 'tls'}:
        parser.error('Use a built-in source name or a configuration path with --provider-file')
    print(f'Delivered {collect(options.source, options.provider_file)} observations.')
