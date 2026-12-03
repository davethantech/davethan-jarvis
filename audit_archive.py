"""Resume signed audit archival with an independently verified receipt cursor."""
from datetime import datetime
import os
from pathlib import Path

import audit_integrity
from audit_retention import capture_segment, publish, verify_retention
from runtime_health import heartbeat, read, write


def archive_once(m, directory, bucket, owner, prefix, days):
    path = Path(directory)
    cursor_file, pending_file = path / 'cursor.json', path / 'pending.json'
    cursor = read(cursor_file, {'id': 0})
    receipt = cursor.get('receipt')
    if receipt:
        if receipt['bucket'] != bucket or not receipt['key'].startswith(prefix.rstrip('/') + '/'):
            raise ValueError('Existing archive cursor points to a different destination')
        verify_retention(bucket, owner, receipt['key'], receipt['version'],
                         datetime.fromisoformat(receipt['retain_until']))
    pending = read(pending_file)
    if pending and pending['records'][-1]['id'] == cursor['id']:
        pending_file.unlink()
        pending = None
    with m.db() as db:
        verified = audit_integrity.verify(db)
        if verified['status'] != 'verified':
            raise ValueError('Audit chain must verify before archival')
        if pending and pending['after'] != cursor['id']:
            raise ValueError('Pending archive does not match the stored cursor')
        if not pending:
            if cursor['id'] == verified['head_id']:
                return False
            pending = capture_segment(db, cursor['id'], 100)
            write(pending_file, pending)
        last = pending['records'][-1]
        present = db.execute('SELECT mac FROM audit_signatures WHERE audit_id=?', (last['id'],)).fetchone()
        if not present or present['mac'] != last['mac']:
            raise ValueError('Pending archive no longer belongs to the current audit chain')
        if capture_segment(db, cursor['id'], len(pending['records'])) != pending:
            raise ValueError('Pending archive differs from the verified audit records')
    object_name = f"segment-{pending['records'][0]['id']}-{last['id']}-{last['mac']}.json"
    receipt = publish(pending_file, bucket, owner, prefix, days, object_name=object_name)
    write(cursor_file, {'id': last['id'], 'receipt': receipt})
    pending_file.unlink()
    return True


def main():
    import fcntl
    import app

    directory = Path(os.environ['JARVIS_ARCHIVE_STATE_DIR'])
    health = os.getenv('JARVIS_ARCHIVE_STATUS_FILE')
    with (directory / 'archive.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            for _ in range(20):
                if not archive_once(app, directory, os.environ['JARVIS_ARCHIVE_BUCKET'],
                                    os.environ['JARVIS_ARCHIVE_BUCKET_OWNER'],
                                    os.environ['JARVIS_ARCHIVE_PREFIX'],
                                    int(os.environ['JARVIS_ARCHIVE_RETENTION_DAYS'])):
                    break
        except Exception:
            heartbeat(health, 'failed')
            raise
        heartbeat(health, 'ok')


if __name__ == '__main__':
    main()
