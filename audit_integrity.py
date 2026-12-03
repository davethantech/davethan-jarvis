"""Keyed integrity checks for the append-only portion of the audit log."""
import hashlib
import hmac
import json
from credentials import secret


def key():
    value = secret('JARVIS_AUDIT_HMAC_KEY')
    if value and (len(value) < 32 or not value.isascii()):
        raise RuntimeError('Audit integrity key must contain at least 32 ASCII characters')
    return value.encode()


def key_id(secret_value):
    return hmac.new(secret_value, b'jarvis-audit-key-check-v1', hashlib.sha256).hexdigest()


def keyring():
    initial = key()
    configured = secret('JARVIS_AUDIT_KEYRING_JSON')
    values = json.loads(configured) if configured else []
    if not isinstance(values, list) or any(
        not isinstance(value, str) or not value.isascii() or len(value) < 32 for value in values
    ):
        raise RuntimeError('Invalid audit keyring')
    keys = [value.encode() for value in values]
    if initial:
        keys.append(initial)
    return {key_id(value): value for value in keys}


def mac(secret, previous, id, actor, event, details, created):
    payload = json.dumps([previous, id, actor, event, details, created], separators=(',', ':')).encode()
    return hmac.new(secret, payload, hashlib.sha256).hexdigest()


def state(db):
    db.execute('UPDATE audit_chain SET singleton=singleton WHERE singleton=1')
    return db.execute('SELECT first_id,head_id,head_mac,key_check FROM audit_chain WHERE singleton=1').fetchone()


def append(db, actor, event, details, created):
    chain = state(db)
    keys = keyring()
    active = chain['key_check'] if chain['head_id'] is not None else (key_id(key()) if key() else '')
    signing = keys.get(active)
    if chain['head_id'] is not None and not signing:
        raise RuntimeError('The configured audit integrity key does not match this database')
    append_signed(db, chain, actor, event, details, created, signing)


def append_signed(db, chain, actor, event, details, created, signing):
    id = db.execute('INSERT INTO audit(actor,event,details,created) VALUES(?,?,?,?)',
                    (actor, event, details, created)).lastrowid
    if signing:
        active = key_id(signing)
        signature = mac(signing, chain['head_mac'], id, actor, event, details, created)
        db.execute('INSERT INTO audit_signatures(audit_id,mac,key_id) VALUES(?,?,?)', (id, signature, active))
        db.execute('''UPDATE audit_chain SET first_id=COALESCE(first_id,?),head_id=?,head_mac=?,
            key_check=? WHERE singleton=1''', (id, id, signature, active))


def verify(db):
    keys = keyring()
    chain = state(db)
    if not keys or chain['first_id'] is None:
        return {'status': 'unavailable', 'verified_records': 0}
    coverage = db.execute('SELECT min(id) AS first_id,max(id) AS last_id,count(*) AS total FROM audit').fetchone()
    signed = db.execute('SELECT count(*) AS total FROM audit_signatures').fetchone()['total']
    if (coverage['total'] == 0 or coverage['first_id'] != chain['first_id']
            or coverage['last_id'] != chain['head_id'] or signed != coverage['total']):
        return {'status': 'mismatch', 'verified_records': 0,
                'first_mismatch': coverage['first_id'] or chain['first_id']}
    previous = ''
    count = 0
    head = None
    row_key = None
    with_rows = db.execute('''SELECT a.id,a.actor,a.event,a.details,a.created,s.mac,s.key_id
        FROM audit a LEFT JOIN audit_signatures s ON s.audit_id=a.id
        WHERE a.id>=? ORDER BY a.id''', (chain['first_id'],))
    for row in with_rows:
        row_key = row['key_id'] or chain['key_check']
        signing = keys.get(row_key)
        if not signing:
            return {'status': 'mismatch', 'verified_records': count, 'first_mismatch': row['id']}
        expected = mac(signing, previous, row['id'], row['actor'], row['event'], row['details'], row['created'])
        if not row['mac'] or not hmac.compare_digest(expected, row['mac']):
            return {'status': 'mismatch', 'verified_records': count, 'first_mismatch': row['id']}
        previous, head = row['mac'], row['id']
        count += 1
    if head != chain['head_id'] or row_key != chain['key_check'] or not hmac.compare_digest(previous, chain['head_mac']):
        return {'status': 'mismatch', 'verified_records': count}
    return {'status': 'verified', 'verified_records': count, 'first_id': chain['first_id'],
            'head_id': head, 'head_mac': previous}



def bootstrap_existing(db):
    """Sign the existing unsigned audit history once as an explicit activation baseline.

    This does not prove that legacy records were untampered before this operation.
    It refuses to overwrite or silently re-sign any chain that already has signatures.
    """
    signing = key()
    if not signing:
        raise ValueError('Configure JARVIS_AUDIT_HMAC_KEY before signing the audit baseline')
    chain = state(db)
    signatures = db.execute('SELECT count(*) AS n FROM audit_signatures').fetchone()['n']
    if chain['head_id'] is not None or chain['first_id'] is not None or chain['key_check'] or signatures:
        verified = verify(db)
        if verified['status'] == 'verified':
            return verified
        raise ValueError('An existing or partial audit chain is present; refusing to replace it')
    rows = db.execute('SELECT id,actor,event,details,created FROM audit ORDER BY id').fetchall()
    previous = ''
    first_id = None
    last_id = None
    for row in rows:
        signature = mac(signing, previous, row['id'], row['actor'], row['event'],
                        row['details'], row['created'])
        db.execute('INSERT INTO audit_signatures(audit_id,mac,key_id) VALUES(?,?,?)',
                   (row['id'], signature, key_id(signing)))
        previous = signature
        first_id = row['id'] if first_id is None else first_id
        last_id = row['id']
    if last_id is not None:
        db.execute('UPDATE audit_chain SET first_id=?,head_id=?,head_mac=?,key_check=? WHERE singleton=1',
                   (first_id, last_id, previous, key_id(signing)))
    result = verify(db)
    if result['status'] != 'verified':
        raise ValueError('Audit baseline signing failed verification')
    return result

def rotate(db, replacement_id, created):
    verified = verify(db)
    chain = state(db)
    replacement = keyring().get(replacement_id)
    if verified['status'] != 'verified' or not replacement or replacement_id == chain['key_check']:
        raise ValueError('Rotation requires a verified chain and a different configured key')
    db.execute('UPDATE audit_signatures SET key_id=? WHERE key_id IS NULL', (chain['key_check'],))
    details = json.dumps({'from_key_id': chain['key_check'], 'to_key_id': replacement_id}, sort_keys=True)
    append_signed(db, chain, None, 'audit.key_rotated', details, created, replacement)


if __name__ == '__main__':
    import argparse
    import app

    parser = argparse.ArgumentParser(description='Audit signing and verification utility')
    parser.add_argument('operation', choices=('verify', 'bootstrap-existing'))
    arguments = parser.parse_args()
    with app.db() as db:
        if arguments.operation == 'bootstrap-existing':
            result = bootstrap_existing(db)
        else:
            result = verify(db)
        print(json.dumps(result, sort_keys=True))
        if result.get('status') != 'verified':
            raise SystemExit(1)
