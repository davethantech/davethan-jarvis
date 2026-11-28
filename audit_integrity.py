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


def mac(secret, previous, id, actor, event, details, created):
    payload = json.dumps([previous, id, actor, event, details, created], separators=(',', ':')).encode()
    return hmac.new(secret, payload, hashlib.sha256).hexdigest()


def state(db):
    db.execute('UPDATE audit_chain SET singleton=singleton WHERE singleton=1')
    return db.execute('SELECT first_id,head_id,head_mac,key_check FROM audit_chain WHERE singleton=1').fetchone()


def append(db, actor, event, details, created):
    secret = key()
    # Serialize audit writes on both supported databases.
    chain = state(db)
    key_check = hmac.new(secret, b'jarvis-audit-key-check-v1', hashlib.sha256).hexdigest() if secret else ''
    if chain['head_id'] is not None and not hmac.compare_digest(chain['key_check'], key_check):
        raise RuntimeError('The configured audit integrity key does not match this database')
    id = db.execute('INSERT INTO audit(actor,event,details,created) VALUES(?,?,?,?)',
                    (actor, event, details, created)).lastrowid
    if secret:
        signature = mac(secret, chain['head_mac'], id, actor, event, details, created)
        db.execute('INSERT INTO audit_signatures(audit_id,mac) VALUES(?,?)', (id, signature))
        db.execute('''UPDATE audit_chain SET first_id=COALESCE(first_id,?),head_id=?,head_mac=?,
            key_check=? WHERE singleton=1''', (id, id, signature, key_check))


def verify(db):
    secret = key()
    chain = state(db)
    if not secret or chain['first_id'] is None:
        return {'status': 'unavailable', 'verified_records': 0}
    previous = ''
    count = 0
    head = None
    with_rows = db.execute('''SELECT a.id,a.actor,a.event,a.details,a.created,s.mac
        FROM audit a LEFT JOIN audit_signatures s ON s.audit_id=a.id
        WHERE a.id>=? ORDER BY a.id''', (chain['first_id'],))
    for row in with_rows:
        expected = mac(secret, previous, row['id'], row['actor'], row['event'], row['details'], row['created'])
        if not row['mac'] or not hmac.compare_digest(expected, row['mac']):
            return {'status': 'mismatch', 'verified_records': count, 'first_mismatch': row['id']}
        previous, head = row['mac'], row['id']
        count += 1
    if head != chain['head_id'] or not hmac.compare_digest(previous, chain['head_mac']):
        return {'status': 'mismatch', 'verified_records': count}
    return {'status': 'verified', 'verified_records': count, 'first_id': chain['first_id'],
            'head_id': head, 'head_mac': previous}
