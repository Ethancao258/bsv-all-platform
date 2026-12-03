"""Read-only release inventory and exact private file checks."""
import importlib.util
import hashlib
import json
import subprocess
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[2]
PATH=ROOT/"platform/lighthouse/bsv1/catalog/preflight-knowledge.py"
spec=importlib.util.spec_from_file_location("knowledge_preflight",PATH)
mod=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
def test_release_inventory_checks_exact_head():
    head=subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True).strip()
    result=mod.verify(ROOT,head)
    assert len(result)==len(mod.FILES)
    with pytest.raises(ValueError,match="HEAD_MISMATCH"):mod.verify(ROOT,"0"*40)
def test_private_source_manifest_rejects_wrong_bytes(tmp_path):
    manifest=tmp_path/"manifest.json"
    data={}
    for name in mod.PRIVATE:
        p=tmp_path/name
        p.write_text("synthetic fixture",encoding="utf-8")
        data[name]={"path":str(p),"sha256":hashlib.sha256(p.read_bytes()).hexdigest()}
    manifest.write_text(json.dumps(data))
    assert set(mod.verify_private(manifest))==set(mod.PRIVATE)
    (tmp_path/mod.PRIVATE[0]).write_text("changed")
    with pytest.raises(ValueError,match="PRIVATE_HASH_MISMATCH"):mod.verify_private(manifest)
