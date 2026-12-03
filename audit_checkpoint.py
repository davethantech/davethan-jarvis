"""Export and verify audit heads using independently retained checkpoint files."""
import argparse
import hmac
import json
import os
from pathlib import Path

import audit_integrity


def capture(db):
    status = audit_integrity.verify(db)
    if status['status'] != 'verified':
        raise ValueError('Expected a valid signed audit chain')
    return {'version': 1, 'head_id': status['head_id'], 'head_mac': status['head_mac']}


def write_checkpoint(path, checkpoint):
    # Exclusive creation prevents the exporter from replacing an existing checkpoint.
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
    with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
        json.dump(checkpoint, handle, sort_keys=True)
        handle.write('\n')
        handle.flush()
        os.fsync(handle.fileno())


def verify_checkpoint(db, checkpoint):
    current = capture(db)
    head_id = checkpoint.get('head_id')
    expected = checkpoint.get('head_mac')
    if (checkpoint.get('version') != 1 or type(head_id) is not int or
            not isinstance(expected, str) or len(expected) != 64 or not expected.isascii()):
        raise ValueError('Invalid checkpoint format')
    if head_id > current['head_id']:
        return False
    historical = db.execute('SELECT mac FROM audit_signatures WHERE audit_id=?', (head_id,)).fetchone()
    return bool(historical and hmac.compare_digest(historical['mac'], expected))


def main():
    import app

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=['export', 'verify', 'rotate', 'key-ids'])
    parser.add_argument('target', nargs='?')
    args = parser.parse_args()
    if args.operation == 'key-ids':
        for key_id in audit_integrity.keyring():
            print(key_id)
        return
    if not args.target:
        parser.error('A checkpoint path or replacement key ID is required')
    with app.db() as db:
        if args.operation == 'rotate':
            audit_integrity.rotate(db, args.target, app.now())
            return
        if args.operation == 'export':
            checkpoint = capture(db)
        else:
            with Path(args.target).open(encoding='utf-8') as handle:
                checkpoint = json.load(handle)
            if not verify_checkpoint(db, checkpoint):
                parser.exit(1, 'Checkpoint mismatch or audit history rolled back.\n')
            print('Checkpoint verified.')
            return
    write_checkpoint(Path(args.target), checkpoint)


if __name__ == '__main__':
    main()
