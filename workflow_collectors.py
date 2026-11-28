"""Read approved staging sources and normalize their events for n8n."""
import argparse
from datetime import datetime, timezone
import hashlib
from urllib.parse import urlsplit

import httpx

from github_activity import activity
from integrations import config, enabled, mail_preview


def normalized(source):
    if source == 'github':
        result = activity()
        if result['commits_truncated'] or result['pull_requests_incomplete']:
            raise ValueError('GitHub activity response is incomplete')
        # The rolling window can change during a day. Dedupe identical daily snapshots.
        day = datetime.now(timezone.utc).date().isoformat()
        key = hashlib.sha256(f"{day}:{result['repository']}:{result['commits']}:{result['pull_requests']}".encode()).hexdigest()
        return 'wf05', [{
            'event_id': key, 'asset': result['repository'], 'commits': result['commits'],
            'pull_requests': result['pull_requests'],
        }]
    mailbox, = config('JARVIS_COLLECTOR_MAILBOX_ID')
    rows = mail_preview()
    return 'wf07', [{
        'event_id': hashlib.sha256(f"{mailbox}:{row['uid']}:{row['date']}".encode()).hexdigest(),
        'asset': 'Staging mailbox', 'subject': row['subject'],
    } for row in rows if row['subject']]


def collect(source):
    enabled('JARVIS_COLLECTORS_ENABLED')
    base, host, token = config('JARVIS_COLLECTOR_N8N_URL', 'JARVIS_COLLECTOR_N8N_HOST',
                               'JARVIS_COLLECTOR_N8N_TOKEN')
    url = urlsplit(base)
    if (url.scheme != 'https' or url.hostname != host or url.username or url.password
        or url.query or url.fragment or url.path not in {'', '/'}
        or len(token) < 24 or not token.isascii()):
        raise ValueError('Configure an approved staging n8n endpoint and event credential')
    workflow, events = normalized(source)
    with httpx.Client(timeout=10, trust_env=False, follow_redirects=False) as client:
        for event in events:
            response = client.post(base.rstrip('/') + '/webhook/jarvis-' + workflow,
                                   headers={'Authorization': 'Bearer ' + token}, json=event)
            response.raise_for_status()
    return len(events)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', choices=['github', 'mail'])
    print(f'Delivered {collect(parser.parse_args().source)} observations.')
