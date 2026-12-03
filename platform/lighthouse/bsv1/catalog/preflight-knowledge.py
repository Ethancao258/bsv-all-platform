#!/usr/bin/env python3
"""Read-only P0 knowledge release inventory. Does not deploy, migrate, or read secrets."""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

FILES=(
    "services/api/identity/api.py",
    "services/api/identity/hq_catalog_api.py",
    "services/api/identity/knowledge_ui_api.py",
    "services/api/bsv1/knowledge_core.py",
    "services/api/bsv1/pg_adapter.py",
    "services/api/bsv1/knowledge_live_backend.py",
    "services/api/bsv1/knowledge_migration.py",
    "tests/bsv1/test_catalog_pg17.py",
    "services/api/bsv1/bsv_hq_release_worker.py",
    "platform/lighthouse/bsv1/catalog/knowledge_migrations/001_knowledge.sql",
    "platform/lighthouse/bsv1/catalog/knowledge_migrations/002_knowledge_roles.sql",
    "domains/workforce/identity/core.py",
    "apps/hq-console/identity/catalog.html",
    "apps/hq-console/identity/catalog.js",
    "apps/hq-console/identity/catalog.css",
    "apps/hq-console/identity/knowledge-manager.js",
    "apps/hq-console/identity/knowledge-ui.js",
    "apps/hq-console/identity/knowledge-ui.css",
    "apps/staff-center/identity/knowledge.html",
    "apps/staff-center/identity/workbench.html",
    "apps/staff-center/identity/workbench.js",
    "platform/lighthouse/internal-stage/ingress.py",
    "docs/ops/KNOWLEDGE_UI_ADAPTER_R2.md",
    "docs/ops/P0_KNOWLEDGE_ONE_PASS_R3.md",
    "platform/lighthouse/bsv1/catalog/preflight-knowledge.py",
    "tests/identity/test_knowledge_ui_api.py",
    "tests/identity/test_knowledge_ui_browser.py",
    "tests/identity/test_hq_catalog_ui_browser.py",
)
PRIVATE=("knowledge_core.py","pg_adapter.py","001_knowledge.sql","knowledge.js","knowledge.css")
SHA=re.compile(r"^[0-9a-f]{40}$")
SHA256=re.compile(r"^[0-9a-f]{64}$")
def git(root,*args):
    return subprocess.run(["git","-C",str(root),*args],check=True,capture_output=True,text=True,timeout=15).stdout.strip()
def sha256(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def verify(root,expected,candidate=None):
    root=root.resolve(strict=True)
    if Path(git(root,"rev-parse","--show-toplevel")).resolve()!=root:raise ValueError("REPO_ROOT_NOT_EXACT")
    if not SHA.fullmatch(expected) or git(root,"rev-parse","HEAD")!=expected:raise ValueError("HEAD_MISMATCH")
    if candidate:
        if not SHA.fullmatch(candidate):raise ValueError("CANDIDATE_SHA_INVALID")
        subprocess.run(["git","-C",str(root),"merge-base","--is-ancestor",candidate,expected],check=True,capture_output=True,timeout=15)
    # Only the module's tracked scope; unrelated untracked files are not touched.
    out=[]
    for rel in FILES:
        path=root/rel
        if not path.is_file() or path.resolve()!=path:raise ValueError("FILE_MISSING_OR_SYMLINK:"+rel)
        git(root,"ls-files","--error-unmatch","--",rel)
        if git(root,"status","--porcelain","--",rel):raise ValueError("FILE_NOT_AT_HEAD:"+rel)
        actual=sha256(path)
        blob=subprocess.run(["git","-C",str(root),"show","HEAD:"+rel],check=True,capture_output=True,timeout=15).stdout
        if hashlib.sha256(blob).hexdigest()!=actual:raise ValueError("FILE_CONTENT_NOT_AT_HEAD:"+rel)
        out.append({"path":rel,"sha256":actual})
    return out
def verify_private(manifest):
    data=json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(data,dict) or set(data)!=set(PRIVATE):raise ValueError("PRIVATE_MANIFEST_KEYS")
    result=[]
    for name in PRIVATE:
        row=data[name]
        if not isinstance(row,dict) or set(row)!={"path","sha256"}:raise ValueError("PRIVATE_MANIFEST_ENTRY:"+name)
        if not isinstance(row["path"],str) or not isinstance(row["sha256"],str):raise ValueError("PRIVATE_MANIFEST_TYPE:"+name)
        path=Path(row["path"])
        if not path.is_absolute() or path.name!=name or not path.is_file() or path.resolve()!=path:raise ValueError("PRIVATE_FILE_MISSING_OR_SYMLINK:"+name)
        if not SHA256.fullmatch(row["sha256"]) or sha256(path)!=row["sha256"]:raise ValueError("PRIVATE_HASH_MISMATCH:"+name)
        result.append(name)
    return result
def runtime(root,unit):
    if not re.fullmatch(r"[A-Za-z0-9_.@-]+\.service",unit) or unit.startswith("-"):raise ValueError("SERVICE_UNIT_INVALID")
    pid=subprocess.run(["systemctl","show","--property=MainPID","--value",unit],capture_output=True,text=True,check=True,timeout=10).stdout.strip()
    if not pid.isdigit() or int(pid)<=1:raise ValueError("SERVICE_NOT_RUNNING")
    cwd=(Path("/proc")/pid/"cwd").resolve(strict=True)
    if not cwd.is_relative_to(root):raise ValueError("RUNTIME_CWD_OUTSIDE_RELEASE_ROOT")
    # CWD only corroborates release location; does not prove loaded Python module SHA.
    return {"unit":unit,"pid":int(pid),"cwd_matches_release_root":True}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo",required=True,type=Path)
    p.add_argument("--expect-sha",required=True)
    p.add_argument("--candidate-sha")
    p.add_argument("--private-manifest",type=Path)
    p.add_argument("--runtime-unit")
    a=p.parse_args()
    try:
        root=a.repo.resolve(strict=True)
        out={"status":"SOURCE_INVENTORY_OK","head":a.expect_sha,"files":verify(root,a.expect_sha,a.candidate_sha),"private_source":"NOT_CHECKED","runtime":"NOT_CHECKED","activation":"NOT_VERIFIED"}
        if a.private_manifest:out["private_source"]={"matched_files":verify_private(a.private_manifest)}
        if a.runtime_unit:out["runtime"]=runtime(root,a.runtime_unit)
        print(json.dumps(out,ensure_ascii=False,indent=2))
        return 0
    except (ValueError,OSError,subprocess.SubprocessError) as exc:
        # Never print command stderr, environment, private filenames' parent paths or source data.
        code=str(exc) if isinstance(exc,ValueError) and re.fullmatch(r"[A-Z0-9_]+(?::[a-zA-Z0-9_./-]+)?",str(exc)) else "INVENTORY_CHECK_FAILED"
        print(json.dumps({"status":"BLOCKED","code":code,"activation":"NOT_VERIFIED"}))
        return 2
if __name__=="__main__":sys.exit(main())
