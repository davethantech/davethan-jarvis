"""Explicit SQLite/PostgreSQL portability for the existing pilot SQL."""
import re
import sqlite3
from contextlib import contextmanager
import os
from credentials import secret

BASE_SCHEMA = """CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE NOT NULL,password TEXT NOT NULL,role TEXT NOT NULL,active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id INTEGER REFERENCES users(id),csrf TEXT NOT NULL,expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS records(id INTEGER PRIMARY KEY,kind TEXT NOT NULL,name TEXT NOT NULL,status TEXT NOT NULL,notes TEXT NOT NULL,created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,actor INTEGER,event TEXT,details TEXT,created TEXT);
CREATE TABLE IF NOT EXISTS documents(id INTEGER PRIMARY KEY,title TEXT,body TEXT,visibility TEXT,created TEXT);
CREATE TABLE IF NOT EXISTS approvals(id INTEGER PRIMARY KEY,actor INTEGER,action TEXT,payload TEXT,payload_hash TEXT,status TEXT,reviewer INTEGER,created TEXT);
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY,user_id INTEGER,prompt TEXT,answer TEXT,created TEXT);
CREATE TABLE IF NOT EXISTS attempts(key TEXT PRIMARY KEY,count INTEGER,until INTEGER);
CREATE TABLE IF NOT EXISTS workflow_runs(id INTEGER PRIMARY KEY, workflow TEXT, actor INTEGER, result TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS agent_profiles(id INTEGER PRIMARY KEY, name TEXT, department TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS oidc_states(state TEXT PRIMARY KEY,nonce TEXT,verifier TEXT,expires INTEGER);
CREATE TABLE IF NOT EXISTS oidc_links(subject TEXT PRIMARY KEY,user_id INTEGER UNIQUE NOT NULL REFERENCES users(id));
"""
MIGRATIONS = (
    (1, BASE_SCHEMA),
    (2, """CREATE TABLE IF NOT EXISTS agent_runs(id INTEGER PRIMARY KEY, profile_id INTEGER NOT NULL REFERENCES agent_profiles(id), actor INTEGER NOT NULL REFERENCES users(id), result TEXT NOT NULL, created TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires);
CREATE INDEX IF NOT EXISTS records_kind ON records(kind);
CREATE INDEX IF NOT EXISTS documents_visibility ON documents(visibility);
CREATE INDEX IF NOT EXISTS agent_runs_actor ON agent_runs(actor);
"""),
    (3, """CREATE TABLE IF NOT EXISTS conversations(id INTEGER PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users(id), title TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS conversation_turns(id INTEGER PRIMARY KEY, conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE, prompt TEXT NOT NULL, answer TEXT NOT NULL, sources TEXT NOT NULL, created TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS conversations_owner ON conversations(owner);
CREATE INDEX IF NOT EXISTS conversation_turns_parent ON conversation_turns(conversation_id);
"""),
    (4, """CREATE TABLE IF NOT EXISTS scheduled_reports(
        workflow TEXT NOT NULL, period_start TEXT NOT NULL, run_id INTEGER REFERENCES workflow_runs(id),
        PRIMARY KEY(workflow, period_start)
    );
"""),
    (5, """CREATE TABLE IF NOT EXISTS workflow_events(
        workflow TEXT NOT NULL,
        event_id TEXT NOT NULL,
        payload_hash TEXT NOT NULL,
        run_id INTEGER REFERENCES workflow_runs(id),
        PRIMARY KEY(workflow, event_id)
    );
"""),
    (6, """CREATE TABLE IF NOT EXISTS agent_tasks(
        id INTEGER PRIMARY KEY, profile_id INTEGER NOT NULL REFERENCES agent_profiles(id),
        actor INTEGER NOT NULL REFERENCES users(id), status TEXT NOT NULL,
        steps INTEGER NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS agent_tasks_owner ON agent_tasks(actor, id);
"""),
    (7, """CREATE TABLE IF NOT EXISTS audit_signatures(
        audit_id INTEGER PRIMARY KEY REFERENCES audit(id), mac TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS audit_chain(
        singleton INTEGER PRIMARY KEY CHECK(singleton=1), first_id INTEGER, head_id INTEGER,
        head_mac TEXT NOT NULL, key_check TEXT
    );
    INSERT INTO audit_chain(singleton,head_mac) VALUES(1,'');
"""),
    (8, """CREATE TABLE IF NOT EXISTS agent_jobs(
        id INTEGER PRIMARY KEY, profile_id INTEGER NOT NULL REFERENCES agent_profiles(id),
        actor INTEGER NOT NULL REFERENCES users(id), prompt TEXT, status TEXT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0, available_at INTEGER NOT NULL,
        lease_token TEXT, lease_until INTEGER, task_id INTEGER REFERENCES agent_tasks(id)
    );
    CREATE INDEX IF NOT EXISTS agent_jobs_dispatch ON agent_jobs(status, available_at, id);
    CREATE INDEX IF NOT EXISTS agent_jobs_actor ON agent_jobs(actor, id);
"""),
    (9, """ALTER TABLE agent_jobs ADD COLUMN result TEXT;
    CREATE TABLE provider_daily_budget(day TEXT PRIMARY KEY, calls INTEGER NOT NULL, micros BIGINT NOT NULL);
    ALTER TABLE audit_signatures ADD COLUMN key_id TEXT;
"""),
    (10, """CREATE TABLE workflow_deliveries(
        run_id INTEGER PRIMARY KEY REFERENCES workflow_runs(id),
        attempts INTEGER NOT NULL, state TEXT NOT NULL, next_attempt BIGINT NOT NULL
    );
"""),
    (11, """CREATE TABLE observation_rate(
        window_id BIGINT PRIMARY KEY, requests INTEGER NOT NULL
    );
    CREATE TABLE knowledge_operations(
        actor INTEGER NOT NULL REFERENCES users(id),
        operation TEXT NOT NULL, request_key TEXT NOT NULL, request_hash TEXT NOT NULL,
        result TEXT, PRIMARY KEY(actor, operation, request_key)
    );
"""),
    (12, """CREATE TABLE assistant_preferences(
        owner INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        preferences TEXT NOT NULL
    );
    CREATE TABLE desktop_requests(
        id INTEGER PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        action TEXT NOT NULL, status TEXT NOT NULL, expires BIGINT NOT NULL, claim_hash TEXT
    );
    CREATE INDEX desktop_requests_owner ON desktop_requests(owner,id);
    CREATE TABLE assistant_screen_limits(
        owner INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, next_at BIGINT NOT NULL
    );
"""),
(13, """
    CREATE TABLE voice_leases(
        token TEXT PRIMARY KEY, owner INTEGER NOT NULL, voice TEXT NOT NULL,
        personality TEXT NOT NULL, expires DOUBLE PRECISION NOT NULL,
        state TEXT NOT NULL, call_id TEXT
    );
    CREATE INDEX voice_leases_owner ON voice_leases(owner);
    CREATE TABLE voice_budget(day TEXT PRIMARY KEY, micros BIGINT NOT NULL);
"""),
(14, """
    ALTER TABLE voice_leases ADD COLUMN enterprise_session TEXT;
    ALTER TABLE voice_leases ADD COLUMN conversation_id INTEGER;
    CREATE TABLE voice_tool_calls(
        lease TEXT NOT NULL REFERENCES voice_leases(token) ON DELETE CASCADE,
        call_id TEXT NOT NULL, name TEXT NOT NULL, status TEXT NOT NULL,
        arguments TEXT, PRIMARY KEY(lease,call_id)
    );
"""),
(15, """
    CREATE TABLE approval_results(
        approval_id INTEGER PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
        result TEXT NOT NULL, created TEXT NOT NULL
    );
"""),
(16, """
    ALTER TABLE sessions ADD COLUMN auth_method TEXT NOT NULL DEFAULT 'password';
"""),
)
ID_TABLES = frozenset(('users','records','audit','documents','approvals','messages','workflow_runs','agent_profiles','agent_runs','conversations','conversation_turns','agent_tasks','agent_jobs','desktop_requests'))

class Row(dict):
    def __getitem__(self, key):
        return tuple(self.values())[key] if isinstance(key, int) else super().__getitem__(key)

class Result:
    def __init__(self, cursor, lastrowid=None):
        self.cursor = cursor
        self.lastrowid = lastrowid
        self.rowcount = cursor.rowcount
    def fetchone(self):
        r = self.cursor.fetchone()
        return Row(r) if r is not None else None
    def fetchall(self):
        return [Row(r) for r in self.cursor.fetchall()]
    def __iter__(self):
        return (Row(r) for r in self.cursor)

class Postgres:
    dialect = 'postgresql'
    def __init__(self, conn):
        self.conn = conn
    def execute(self, sql, params=()):
        # Only internal, fixed SQL statements use this adapter. Never accept user SQL.
        sql = re.sub(r'(?<![A-Za-z0-9_])id INTEGER PRIMARY KEY', 'id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY', sql)
        sql = sql.replace('?', '%s')
        match = re.match(r'\s*INSERT INTO (\w+)\s*\(', sql, re.I)
        returning = match and match.group(1).lower() in ID_TABLES
        if returning:
            sql += ' RETURNING id'
        cur = self.conn.execute(sql, params)
        if returning:
            return Result(cur, cur.fetchone()['id'])
        return Result(cur)

@contextmanager
def connect(path):
    dsn = secret('JARVIS_DATABASE_URL').strip()
    if dsn:
        import psycopg
        from psycopg.rows import dict_row
        with psycopg.connect(dsn, row_factory=dict_row, connect_timeout=5) as conn:
            yield Postgres(conn)
    else:
        if os.getenv('JARVIS_REQUIRE_POSTGRES') == '1':
            raise RuntimeError('PostgreSQL is required but its connection is not configured')
        conn = sqlite3.connect(path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys=ON')
        try:
            with conn:
                yield conn
        finally:
            conn.close()

def migrate(c):
    pg = getattr(c, 'dialect', '') == 'postgresql'
    if pg:
        c.execute('SELECT pg_advisory_xact_lock(72849102)')
    else:
        c.execute('BEGIN IMMEDIATE')
    c.execute('CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY)')
    applied = {r[0] for r in c.execute('SELECT version FROM schema_migrations')}
    if applied - {v for v, _ in MIGRATIONS}:
        raise RuntimeError('Database schema is newer than this application')
    for version, script in MIGRATIONS:
        if version not in applied:
            for statement in script.split(';'):
                if statement.strip():
                    c.execute(statement)
            c.execute('INSERT INTO schema_migrations(version) VALUES(?)', (version,))
    if pg:
        # Extension must be installed by an authorised database administrator.
        c.execute('CREATE TABLE IF NOT EXISTS document_vectors(document_id INTEGER PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE, model TEXT NOT NULL, content_hash TEXT NOT NULL, embedding vector NOT NULL)')
        c.execute('''CREATE TABLE IF NOT EXISTS document_passages(
            document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            start_offset INTEGER NOT NULL,
            end_offset INTEGER NOT NULL,
            model TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            embedding vector NOT NULL,
            PRIMARY KEY(document_id, start_offset)
        )''')
