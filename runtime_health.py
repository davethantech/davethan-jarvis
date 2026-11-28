"""Atomic private JSON markers for staging workers and backup status."""
import json
import os
from pathlib import Path
import tempfile
import time


def write(path, value):
    path = Path(path)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix='.jarvis-state-')
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
            json.dump(value, handle, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def read(path, default=None):
    try:
        with Path(path).open(encoding='utf-8') as handle:
            raw = handle.read(8 * 1024**2 + 1)
    except FileNotFoundError:
        return default
    if len(raw) > 8 * 1024**2:
        raise ValueError('State file exceeds limit')
    return json.loads(raw)


def heartbeat(path, status):
    if path:
        write(path, {'status': status, 'seen': int(time.time())})


def health(path, maximum_age):
    if not path:
        return {'status': 'unconfigured'}
    try:
        marker = read(path)
        age = int(time.time()) - marker['seen'] if marker else None
        if age is None:
            return {'status': 'missing'}
        return {'status': 'stale' if age < 0 or age > maximum_age else marker['status'], 'age_seconds': age}
    except (OSError, ValueError, TypeError, KeyError):
        return {'status': 'invalid'}
