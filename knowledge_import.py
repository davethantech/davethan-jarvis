"""Bounded, transactional import of text and binary knowledge files."""
import base64
import binascii
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
from typing import Literal

from fastapi import Depends, HTTPException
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


def decode(file):
    name = file.filename
    if '/' in name or '\\' in name or any(ord(c) < 32 for c in name):
        raise HTTPException(422, 'Use a filename without a path or control characters')
    suffix = PurePosixPath(name).suffix.lower()
    if suffix not in {'.txt', '.md', '.csv', '.pdf', '.docx', '.odt'}:
        raise HTTPException(422, 'Unsupported knowledge file type')
    try:
        raw = base64.b64decode(file.content_base64, validate=True)
        if suffix in {'.pdf', '.docx', '.odt'}:
            process = subprocess.run(
                [sys.executable, '-I', str(Path(__file__).with_name('document_extract.py')), suffix],
                input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=6, check=True,
                env={key: os.environ[key] for key in ('SystemRoot', 'WINDIR') if key in os.environ},
            )
            body = process.stdout.decode('utf-8')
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
    @m.app.post('/api/knowledge/import')
    def import_batch(batch: ImportBatch, user=Depends(m.perm('knowledge'))):
        files = [decode(file) for file in batch.files]
        ids = []
        with m.db() as db:
            for name, text, visibility in files:
                ids.append(db.execute('''INSERT INTO documents(title,body,visibility,created)
                    VALUES(?,?,?,?)''', (name, text, visibility, m.now())).lastrowid)
            m.audit(db, user['id'], 'knowledge.batch_import', {'document_ids': ids})
        return {'ids': ids}

    @m.app.post('/api/knowledge/reindex')
    def reindex_batch(batch: ReindexBatch, user=Depends(m.perm('knowledge'))):
        if any(id < 1 for id in batch.ids):
            raise HTTPException(422, 'Document IDs must be positive')
        vector_store.settings()
        with m.db() as db:
            vector_store.require_pg(db)
        results = []
        for id in dict.fromkeys(batch.ids):
            try:
                results.append(vector_store.index(m, id, user['id']))
            except HTTPException as error:
                results.append({'document_id': id, 'indexed': False, 'status': error.status_code})
        return {'results': results}
