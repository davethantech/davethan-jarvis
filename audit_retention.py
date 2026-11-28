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


def publish(path, bucket, owner, prefix, days):
    if not re.fullmatch(r'[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]', bucket):
        raise ValueError('Specify an approved S3 bucket name')
    if not re.fullmatch(r'[0-9]{12}', owner) or not re.fullmatch(r'[a-z0-9][a-z0-9/_-]{0,79}', prefix):
        raise ValueError('Specify the expected AWS account and a safe checkpoint prefix')
    if not 1 <= days <= 3650:
        raise ValueError('Retention must be between 1 and 3650 days')
    expiration = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=days)
    key = f"{prefix.rstrip('/')}/{path.name}"
    arguments = ('--bucket', bucket, '--expected-bucket-owner', owner, '--key', key)
    digest = base64.b64encode(hashlib.sha256(path.read_bytes()).digest()).decode()
    receipt = aws(
        'put-object', *arguments, '--body', str(path), '--if-none-match', '*',
        '--checksum-algorithm', 'SHA256', '--checksum-sha256', digest,
        '--object-lock-mode', 'COMPLIANCE', '--object-lock-retain-until-date', expiration.isoformat(),
    )
    version = receipt.get('VersionId')
    if not version or version == 'null':
        raise RuntimeError('Object lock requires a versioned receipt')
    observed = aws('get-object-retention', *arguments, '--version-id', version)['Retention']
    retain_until = datetime.fromisoformat(observed['RetainUntilDate'].replace('Z', '+00:00'))
    if observed['Mode'] != 'COMPLIANCE' or retain_until < expiration:
        raise RuntimeError('Storage did not confirm the required retention')
    return {'bucket': bucket, 'key': key, 'version': version, 'retain_until': retain_until.isoformat()}


def main():
    import app

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--bucket', required=True)
    parser.add_argument('--owner', required=True)
    parser.add_argument('--prefix', required=True)
    parser.add_argument('--days', required=True, type=int)
    arguments = parser.parse_args()
    with app.db() as db:
        checkpoint = capture(db)
    path = arguments.directory / f"head-{checkpoint['head_id']}-{checkpoint['head_mac']}.json"
    write_checkpoint(path, checkpoint)
    print(json.dumps(publish(path, arguments.bucket, arguments.owner, arguments.prefix, arguments.days)))


if __name__ == '__main__':
    main()
