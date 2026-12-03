"""Translate bounded provider pages into typed Jarvis events."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from credentials import secret
from collector_retry import retry_remote
from operational_workflows import Event


FIELDS = {
    'WF02': ('state',), 'WF08': ('topic',), 'WF09': ('days_remaining', 'completed'),
    'WF10': (), 'WF11': ('impact', 'topic'), 'WF12': ('days_remaining', 'completed'),
    'WF13': ('outcome',), 'WF14': ('days_remaining', 'completed'), 'WF16': ('severity',),
    'WF17': (), 'WF18': (), 'WF19': ('error_count', 'window_minutes'), 'WF20': (),
}
PATH = r'^[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9_-]+){0,7}$'
CONTRACT = TypeAdapter(Event)
MAX_RESPONSE = 256_000


class Source(BaseModel):
    model_config = ConfigDict(extra='forbid')
    workflow: str = Field(pattern=r'^WF[0-9]{2}$')
    name: str = Field(pattern=r'^[a-z0-9][a-z0-9_-]{0,39}$')
    url: str = Field(max_length=500)
    host: str = Field(max_length=253)
    token_credential: str = Field(pattern=r'^JARVIS_SOURCE_[A-Z0-9_]{1,50}_TOKEN$')
    items: str = Field(default='events', pattern=PATH)
    identity: str = Field(default='id', pattern=PATH)
    revision: str = Field(default='revision', pattern=PATH)
    asset: str = Field(default='asset', pattern=PATH)
    fields: dict[str, str] = Field(default_factory=dict)


def read_path(record, path):
    for key in path.split('.'):
        record = record[key]
    return record


def normalize(source, payload):
    allowed = FIELDS.get(source.workflow)
    if allowed is None or set(source.fields) != set(allowed) or any(
        not re.fullmatch(PATH, path) for path in source.fields.values()
    ):
        raise ValueError('Source mapping does not match workflow contract')
    records = read_path(payload, source.items)
    if not isinstance(records, list) or len(records) > 100:
        raise ValueError('Expected at most 100 records per source page')
    events = {}
    for record in records:
        identity = read_path(record, source.identity)
        revision = read_path(record, source.revision)
        if any(type(value) not in {str, int} or not str(value) or len(str(value)) > 128
               for value in (identity, revision)):
            raise ValueError('Provider identity and revision must be bounded scalars')
        # Deadline observations need to be able to alert again on a later day.
        period = datetime.now(timezone.utc).date().isoformat() if source.workflow in {'WF09', 'WF12', 'WF14'} else None
        key = hashlib.sha256(json.dumps([source.name, identity, revision, period]).encode()).hexdigest()
        values = {field: read_path(record, path) for field, path in source.fields.items()}
        event = CONTRACT.validate_python(dict(values, asset=read_path(record, source.asset),
                                             workflow=source.workflow, event_id=key))
        wire = event.model_dump(exclude={'workflow'})
        if key in events and events[key] != wire:
            raise ValueError('Conflicting source records use the same identity and revision')
        events[key] = wire
    return source.workflow.lower(), list(events.values())


def load(path):
    with Path(path).open('rb') as handle:
        data = handle.read(16385)
    if len(data) > 16384:
        raise ValueError('Source configuration exceeds limit')
    return Source.model_validate_json(data)


def pull(source):
    endpoint = urlsplit(source.url)
    token = secret(source.token_credential)
    if (endpoint.scheme != 'https' or endpoint.hostname != source.host
        or endpoint.username or endpoint.password or endpoint.fragment
        or endpoint.port not in {443, None} or not token.isascii() or len(token) < 24):
        raise ValueError('Source endpoint or credential is invalid')
    headers = {'Authorization': 'Bearer ' + token, 'Accept': 'application/json'}
    with httpx.Client(timeout=5, trust_env=False, follow_redirects=False) as client:
        def fetch():
            with client.stream('GET', source.url, headers=headers) as response:
                response.raise_for_status()
                result = bytearray()
                for chunk in response.iter_bytes(chunk_size=16384):
                    result.extend(chunk)
                    if len(result) > MAX_RESPONSE:
                        raise ValueError('Provider response exceeds limit')
                return result

        payload = retry_remote(fetch)
    return normalize(source, json.loads(payload))
