import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import vector_store as v
import pytest
from fastapi import HTTPException

def test_vector_literal():
    assert v.literal([1,2.5])=='[1.0,2.5]'
    for values in ([],[float('nan')],[float('inf')],[0,0]):
        with pytest.raises(ValueError): v.literal(values)

def test_fingerprint_changes():
    assert v.fingerprint({'title':'a','body':'b'})!=v.fingerprint({'title':'a','body':'c'})

def test_vector_disabled(monkeypatch):
    monkeypatch.delenv('JARVIS_VECTOR_ENABLED',raising=False)
    with pytest.raises(HTTPException) as e: v.settings()
    assert e.value.status_code==503

def test_sqlite_rejected():
    with pytest.raises(HTTPException) as e: v.require_pg(object())
    assert e.value.status_code==503
