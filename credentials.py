"""Read service credentials from systemd's runtime directory, with local fallback."""
import os
from pathlib import Path


def secret(name):
    directory = os.getenv('CREDENTIALS_DIRECTORY')
    if directory:
        try:
            with (Path(directory) / name).open(encoding='utf-8') as handle:
                value = handle.read(16385).rstrip('\r\n')
        except FileNotFoundError:
            pass
        else:
            if not value or len(value) > 16384 or '\x00' in value:
                raise RuntimeError(f'Invalid service credential: {name}')
            return value
    return os.getenv(name, '')
