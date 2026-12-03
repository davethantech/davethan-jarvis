"""Deliver bounded notices to one configured, idempotent staging relay."""
import re
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException

from integrations import config, enabled


def deliver(namespace, identity, body):
    enabled('JARVIS_NOTIFICATION_RELAY_ENABLED')
    url, hostname, token, instance = config(
        'JARVIS_NOTIFICATION_RELAY_URL', 'JARVIS_NOTIFICATION_RELAY_HOST',
        'JARVIS_NOTIFICATION_RELAY_TOKEN', 'JARVIS_NOTIFICATION_INSTANCE',
    )
    try:
        endpoint = urlsplit(url)
        port = endpoint.port
    except ValueError:
        raise HTTPException(503, 'Notification relay configuration is invalid')
    if (endpoint.scheme != 'https' or endpoint.hostname != hostname or endpoint.username
        or endpoint.password or endpoint.query or endpoint.fragment
        or port not in {443, None}
        or not re.fullmatch(r'[a-z0-9][a-z0-9-]{2,63}', instance)
        or len(token) < 24 or not token.isascii()):
        raise HTTPException(503, 'Notification relay configuration is invalid')
    key = f'{instance}:{namespace}:{identity}'
    try:
        with httpx.Client(timeout=5, trust_env=False, follow_redirects=False) as client:
            response = client.post(url, headers={
                'Authorization': 'Bearer ' + token, 'Idempotency-Key': key,
            }, json=body)
            response.raise_for_status()
            if response.json().get('idempotency_key') != key:
                raise ValueError('Relay did not acknowledge the idempotency key')
    except (httpx.HTTPError, ValueError, AttributeError):
        raise HTTPException(502, 'Notification relay delivery was not confirmed')
    return key
