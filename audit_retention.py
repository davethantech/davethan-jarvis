"""Publish an audit checkpoint into independently managed S3 Object Lock storage."""
import argparse
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess

from audit_checkpoint import capture, write_checkpoint


def aws(*arguments):
    response = subprocess.run(
        ['aws', 's3api', *arguments, '--no-cli-pager', '--output', 'json'],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=45, check=True,
    )
    return json.loads(response.stdout)


def publish(path, bucket, owner, prefix, days, object_name=None):
    if not re.fullmatch(r'[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]', bucket):
        raise ValueError('Specify an approved S3 bucket name')
    if not re.fullmatch(r'[0-9]{12}', owner) or not re.fullmatch(r'[a-z0-9][a-z0-9/_-]{0,79}', prefix):
        raise ValueError('Specify the expected AWS account and a safe checkpoint prefix')
    if not 1 <= days <= 3650:
        raise ValueError('Retention must be between 1 and 3650 days')
    expiration = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).replace(microsecond=0) + timedelta(days=days)
    if expiration <= datetime.now(timezone.utc):
        raise ValueError('Checkpoint retention deadline has elapsed')
    key = f"{prefix.rstrip('/')}/{object_name or path.name}"
    arguments = ('--bucket', bucket, '--expected-bucket-owner', owner, '--key', key)
    digest = base64.b64encode(hashlib.sha256(path.read_bytes()).digest()).decode()
    try:
        receipt = aws(
            'put-object', *arguments, '--body', str(path), '--if-none-match', '*',
            '--checksum-algorithm', 'SHA256', '--checksum-sha256', digest,
            '--server-side-encryption', 'AES256',
            '--object-lock-mode', 'COMPLIANCE', '--object-lock-retain-until-date', expiration.isoformat(),
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        # A successful upload may outlive the client. Reuse only an exact encrypted match.
        receipt = aws('head-object', *arguments, '--checksum-mode', 'ENABLED')
        if receipt.get('ChecksumSHA256') != digest or receipt.get('ServerSideEncryption') != 'AES256':
            raise RuntimeError('Existing audit artifact content could not be verified')
        observed_deadline = datetime.fromisoformat(receipt['ObjectLockRetainUntilDate'].replace('Z', '+00:00'))
        if receipt.get('ObjectLockMode') != 'COMPLIANCE' or observed_deadline < expiration:
            raise RuntimeError('Existing audit artifact violates retention policy')
    version = receipt.get('VersionId')
    if not version or version == 'null':
        raise RuntimeError('Object lock requires a versioned receipt')
    retain_until = verify_retention(bucket, owner, key, version, expiration)
    return {'bucket': bucket, 'key': key, 'version': version, 'retain_until': retain_until.isoformat()}


def verify_retention(bucket, owner, key, version, expiration):
    observed = aws('get-object-retention', '--bucket', bucket, '--expected-bucket-owner', owner,
                   '--key', key, '--version-id', version)['Retention']
    retain_until = datetime.fromisoformat(observed['RetainUntilDate'].replace('Z', '+00:00'))
    if observed['Mode'] != 'COMPLIANCE' or retain_until < expiration:
        raise RuntimeError('Storage did not confirm the required retention')
    return retain_until


def capture_segment(db, after, limit):
    if after < 0 or not 1 <= limit <= 500:
        raise ValueError('Use a nonnegative cursor and a segment limit from 1 to 500')
    checkpoint = capture(db)
    previous_mac = ''
    if after:
        prior = db.execute('SELECT mac FROM audit_signatures WHERE audit_id=?', (after,)).fetchone()
        if not prior:
            raise ValueError('The segment cursor is not a signed audit record')
        previous_mac = prior['mac']
    rows = [dict(row) for row in db.execute('''SELECT a.id,a.actor,a.event,a.details,a.created,s.mac,
        COALESCE(s.key_id,c.key_check) AS key_id FROM audit a
        JOIN audit_signatures s ON s.audit_id=a.id CROSS JOIN audit_chain c
        WHERE a.id>? AND a.id<=? ORDER BY a.id LIMIT ?''', (after, checkpoint['head_id'], limit))]
    if not rows:
        raise ValueError('No additional signed records')
    segment = {'version': 1, 'kind': 'signed_audit_segment',
               'after': after, 'previous_mac': previous_mac, 'records': rows}
    if len(json.dumps(segment).encode()) > 8 * 1024**2:
        raise ValueError('Segment exceeds eight MiB. Reduce the limit.')
    return segment


def main():
    import app

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--bucket', required=True)
    parser.add_argument('--owner', required=True)
    parser.add_argument('--prefix', required=True)
    parser.add_argument('--days', required=True, type=int)
    parser.add_argument('--after', type=int, help='Last archived audit ID. Use 0 for the first signed segment.')
    parser.add_argument('--limit', type=int, default=500)
    arguments = parser.parse_args()
    with app.db() as db:
        if arguments.after is None:
            document = capture(db)
            name = f"head-{document['head_id']}-{document['head_mac']}.json"
        else:
            document = capture_segment(db, arguments.after, arguments.limit)
            first, last = document['records'][0], document['records'][-1]
            name = f"segment-{first['id']}-{last['id']}-{last['mac']}.json"
    path = arguments.directory / name
    write_checkpoint(path, document)
    print(json.dumps(publish(path, arguments.bucket, arguments.owner, arguments.prefix, arguments.days)))


if __name__ == '__main__':
    main()
