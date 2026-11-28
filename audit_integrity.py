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


def rotate(db, replacement_id, created):
    verified = verify(db)
    chain = state(db)
    replacement = keyring().get(replacement_id)
    if verified['status'] != 'verified' or not replacement or replacement_id == chain['key_check']:
        raise ValueError('Rotation requires a verified chain and a different configured key')
    db.execute('UPDATE audit_signatures SET key_id=? WHERE key_id IS NULL', (chain['key_check'],))
    details = json.dumps({'from_key_id': chain['key_check'], 'to_key_id': replacement_id}, sort_keys=True)
    append_signed(db, chain, None, 'audit.key_rotated', details, created, replacement)
