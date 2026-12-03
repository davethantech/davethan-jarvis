"""Bounded, transactional import of text and binary knowledge files."""
import base64
import binascii
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import signal
import json
from typing import Literal

from fastapi import Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

import vector_store


class KnowledgeFile(BaseModel):
    model_config = ConfigDict(extra='forbid')
    filename: str = Field(min_length=1, max_length=200)
    content_base64: str = Field(min_length=4, max_length=160000)
    visibility: Literal['staff', 'admin'] = 'admin'


class ImportBatch(BaseModel):
    files: list[KnowledgeFile] = Field(min_length=1, max_length=10)


class ReindexBatch(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=5)


def parser_command(suffix, ocr):
    script = Path(__file__).absolute().with_name('document_extract.py')
    command = [sys.executable, '-I', str(script), suffix] + (['--ocr'] if ocr else [])
    if os.getenv('JARVIS_REQUIRE_PARSER_SANDBOX') != '1':
        return command
    if sys.platform != 'linux' or not Path('/usr/bin/bwrap').is_file():
        raise HTTPException(503, 'Document parser isolation is unavailable')
    roots = dict.fromkeys(['/usr', str(Path(sys.base_prefix).absolute()), str(Path(sys.prefix).absolute())])
    sandbox = ['/usr/bin/bwrap', '--unshare-all', '--die-with-parent', '--proc', '/proc', '--dev', '/dev',
               '--tmpfs', '/tmp', '--ro-bind-try', '/lib', '/lib', '--ro-bind-try', '/lib64', '/lib64',
               '--ro-bind-try', '/etc/fonts', '/etc/fonts']
    for directory in roots:
        sandbox.extend(['--ro-bind', directory, directory])
    return sandbox + ['--ro-bind', str(script), str(script), '--chdir', '/tmp', '--'] + command


def parse_binary(raw, suffix, ocr):
    linux = sys.platform == 'linux'
    with subprocess.Popen(parser_command(suffix, ocr), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, start_new_session=linux,
                          env={key: os.environ[key] for key in ('SystemRoot', 'WINDIR') if key in os.environ}) as process:
        try:
            output, _ = process.communicate(raw, timeout=20 if ocr else 6)
        except subprocess.TimeoutExpired:
            if linux:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                process.kill()
            process.communicate()
            raise
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, 'document parser')
    return output.decode('utf-8')


def decode(file):
    name = file.filename
    if '/' in name or '\\' in name or any(ord(c) < 32 for c in name):
        raise HTTPException(422, 'Use a filename without a path or control characters')
    suffix = PurePosixPath(name).suffix.lower()
    ocr = os.getenv('JARVIS_DOCUMENT_OCR_ENABLED') == '1'
    if suffix not in {'.txt', '.md', '.csv', '.pdf', '.docx', '.odt'} and not (ocr and suffix == '.png'):
        raise HTTPException(422, 'Unsupported knowledge file type')
    try:
        raw = base64.b64decode(file.content_base64, validate=True)
        if suffix in {'.pdf', '.docx', '.odt', '.png'}:
            body = parse_binary(raw, suffix, ocr and suffix in {'.pdf', '.png'})
        else:
            body = raw.decode('utf-8-sig').strip()
    except (binascii.Error, UnicodeDecodeError, ValueError):
        raise HTTPException(422, 'File is not valid base64-encoded UTF-8')
    except (subprocess.SubprocessError, OSError):
        raise HTTPException(422, 'Document could not be extracted within limits')
    if not body or len(body) > 30000 or '\x00' in body:
        raise HTTPException(422, 'File must contain 1 to 30000 text characters without null bytes')
    return name, body, file.visibility


def install(m):
    def prior(db, actor, operation, key, digest):
        row = db.execute('''SELECT request_hash,result FROM knowledge_operations
            WHERE actor=? AND operation=? AND request_key=?''', (actor, operation, key)).fetchone()
        if row and row['request_hash'] != digest:
            raise HTTPException(409, 'Idempotency key already used for a different batch')
        return json.loads(row['result']) if row and row['result'] else None

    def claim(db, actor, operation, key, digest):
        db.execute('''INSERT INTO knowledge_operations(actor,operation,request_key,request_hash)
            VALUES(?,?,?,?) ON CONFLICT DO NOTHING''', (actor, operation, key, digest))
        return prior(db, actor, operation, key, digest)

    def save(db, actor, operation, key, result):
        db.execute('''UPDATE knowledge_operations SET result=?
            WHERE actor=? AND operation=? AND request_key=?''', (json.dumps(result), actor, operation, key))

    @m.app.post('/api/knowledge/import')
    def import_batch(batch: ImportBatch, user=Depends(m.perm('knowledge')),
                     key: str | None = Header(None, alias='Idempotency-Key', min_length=1, max_length=100)):
        actor = user['id']
        digest = m.digest(batch.model_dump_json()) if key else ''
        if key:
            with m.db() as db:
                previous = prior(db, actor, 'import', key, digest)
            if previous:
                return previous
        files = [decode(file) for file in batch.files]
        ids = []
        with m.db() as db:
            if key:
                previous = claim(db, actor, 'import', key, digest)
                if previous:
                    return previous
            for name, text, visibility in files:
                ids.append(db.execute('''INSERT INTO documents(title,body,visibility,created)
                    VALUES(?,?,?,?)''', (name, text, visibility, m.now())).lastrowid)
            m.audit(db, actor, 'knowledge.batch_import', {'document_ids': ids})
            if key:
                save(db, actor, 'import', key, {'ids': ids})
        return {'ids': ids}

    @m.app.post('/api/knowledge/reindex')
    def reindex_batch(batch: ReindexBatch, user=Depends(m.perm('knowledge')),
                      key: str | None = Header(None, alias='Idempotency-Key', min_length=1, max_length=100)):
        if any(id < 1 for id in batch.ids):
            raise HTTPException(422, 'Document IDs must be positive')
        vector_store.settings()
        with m.db() as db:
            vector_store.require_pg(db)
            digest = m.digest(batch.model_dump_json()) if key else ''
            if key:
                claim(db, user['id'], 'reindex', key, digest)
        results = []
        for id in dict.fromkeys(batch.ids):
            operation = f'reindex:{id}'
            if key:
                with m.db() as db:
                    previous = claim(db, user['id'], operation, key, digest)
                if previous:
                    results.append(previous)
                    continue
            try:
                outcome = vector_store.index(m, id, user['id'])
            except HTTPException as error:
                outcome = {'document_id': id, 'indexed': False, 'status': error.status_code}
            if key and outcome['indexed']:
                with m.db() as db:
                    save(db, user['id'], operation, key, outcome)
            results.append(outcome)
        return {'results': results}
