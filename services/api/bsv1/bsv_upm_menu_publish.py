"""Controlled copy-only menu deployment; no sales change and no database writes.
Requires P00 frozen deployment, existing publisher lock and root-approved policy.
Do not schedule independently of existing sale writer.
"""
from __future__ import annotations
import argparse, fcntl, hashlib, json, os, re, stat, tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler, Request
from bsv_upm_menu_copy import candidate, canonical, digest, HEX

LIMIT=8*1024*1024
def file_bytes(path, limit=LIMIT):
    path=Path(path)
    if not path.is_absolute():raise ValueError("absolute paths required")
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as src:
        st=os.fstat(src.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size>limit:raise ValueError("invalid file")
        raw=src.read(limit+1)
        if len(raw)>limit:raise ValueError("file too large")
        return raw
def private_dir(path):
    path=Path(path)
    if not path.is_absolute() or path.resolve()!=path or not path.is_dir():raise ValueError("private directory required")
    for parent in [path,*path.parents]:
        st=parent.lstat()
        if st.st_uid!=0 or st.st_mode&0o022 or not stat.S_ISDIR(st.st_mode):raise ValueError("untrusted directory")
    if path.stat().st_mode&0o077:raise ValueError("private directory permissions")
    return path
def root_json(path):
    path=Path(path);private_dir(path.parent)
    st=path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=0 or st.st_mode&0o077:raise ValueError("root-owned approval required")
    return json.loads(file_bytes(path))
def sha(raw):return hashlib.sha256(raw).hexdigest()
def write_private(path, data):
    raw=canonical(data)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as out:out.write(raw);out.flush();os.fsync(out.fileno())
def active_sha():
    from bsv_hq_ids import repository
    value=repository().source()["sha256"]
    if not HEX.fullmatch(value):raise ValueError("active source invalid")
    return value
def live_readback(url):
    from bsv_hq_live_sale import validate_public_url
    validate_public_url(url)
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self,*args,**kw):raise ValueError("redirect not allowed")
    with build_opener(ProxyHandler({}),NoRedirect()).open(Request(url,headers={"Accept":"application/json","Cache-Control":"no-cache"}),timeout=10) as response:
        raw=response.read(LIMIT+1)
        if len(raw)>LIMIT:raise ValueError("public file too large")
        return json.loads(raw)
def prepare(policy, draft_id, outdir):
    from bsv_hq_release import read_draft, require_grants, assert_source
    from public_menu_projection import from_workbook
    from bsv_v9_import import unpack_v9
    root=Path(policy["draft_root"])
    draft=read_draft(root,draft_id);require_grants(draft)
    rec=json.loads(file_bytes(root/(draft_id+".release.json")))
    active=active_sha()
    source=assert_source(active,root,Path(policy["catalog_dir"]))
    raw=file_bytes(source,64*1024*1024)
    if sha(raw)!=active:raise ValueError("source changed")
    # Freeze exact canonical source bytes before reading, not mutable web files.
    with tempfile.TemporaryDirectory(dir=outdir,prefix="source-") as tmp:
        snap=Path(tmp)/"source.xlsx";snap.write_bytes(raw)
        pages,_,_,_=unpack_v9(snap)
        row=next((x for name,items in pages.items() if name.startswith(draft["domain"]+"_") for x in items if x["id"]==draft["record_id"]),None)
        if row is None or any(str(row["fields"].get(k,"")).strip()!=str(v).strip() for k,v in draft["fields"].items()):raise ValueError("approved fields do not match active canonical data")
        projected=from_workbook(snap)
    previous=json.loads(file_bytes(policy["public_menu_json"]))
    # Only proceed when the actual public URL currently matches the local origin.
    if live_readback(policy["public_menu_url"])!=previous:raise ValueError("public origin mismatch; preserve existing menu")
    payload=candidate(previous,projected,draft,rec,active)
    data={"draft_id":draft_id,"legal_entity":policy["legal_entity"],"active_sha":active,"previous_digest":digest(previous),
          "candidate_digest":digest(payload),"public_menu_json":policy["public_menu_json"],"public_menu_url":policy["public_menu_url"],
          "previous":previous,"candidate":payload}
    write_private(outdir/(draft_id+".candidate.json"),data)
    return {"status":"COPY_CANDIDATE_READY_NOT_PUBLISHED","draft_id":draft_id,"candidate_digest":data["candidate_digest"],"previous_digest":data["previous_digest"],"active_sha":active}
def apply(policy, draft_id, outdir, authorization_path):
    from bsv_hq_live_sale import checked_menu,write_menu
    from bsv_hq_release import read_draft,require_grants
    data=root_json(outdir/(draft_id+".candidate.json"));auth=root_json(authorization_path)
    if (auth.get("status")!="APPROVED_PUBLIC_COPY" or not auth.get("approval_ref") or auth.get("draft_id")!=draft_id
        or auth.get("candidate_digest")!=data["candidate_digest"] or auth.get("previous_digest")!=data["previous_digest"]
        or auth.get("active_sha")!=data["active_sha"] or auth.get("legal_entity")!=policy["legal_entity"]):raise ValueError("exact public candidate approval required")
    expiry=datetime.fromisoformat(auth["expires_at"])
    if expiry.tzinfo is None or expiry<=datetime.now(timezone.utc):raise ValueError("approval expired")
    if (data["draft_id"]!=draft_id or data["legal_entity"]!=policy["legal_entity"] or data["public_menu_json"]!=policy["public_menu_json"]
        or data["public_menu_url"]!=policy["public_menu_url"] or digest(data["candidate"])!=data["candidate_digest"]
        or digest(data["previous"])!=data["previous_digest"] or active_sha()!=data["active_sha"]):raise ValueError("candidate or canonical source changed")
    require_grants(read_draft(Path(policy["draft_root"]),draft_id))
    path=checked_menu(policy["public_menu_json"]);current=json.loads(file_bytes(path))
    result={"draft_id":draft_id,"candidate_digest":data["candidate_digest"],"active_sha":data["active_sha"]}
    if digest(current)==data["previous_digest"]:
        if live_readback(policy["public_menu_url"])!=current:raise ValueError("origin drift")
        write_menu(path,data["candidate"])
    elif digest(current)!=data["candidate_digest"]:raise ValueError("menu baseline changed; regenerate candidate")
    if json.loads(file_bytes(path))!=data["candidate"]:raise ValueError("origin write unverified")
    # A cache delay is not success, and must never trigger a second database import.
    try:verified=live_readback(policy["public_menu_url"])==data["candidate"]
    except Exception:verified=False
    result["status"]="PUBLIC_COPY_ACTIVE" if verified else "PUBLIC_COPY_ORIGIN_WRITTEN_HTTPS_PENDING"
    if verified:
        receipt=outdir/(draft_id+".menu-receipt.json")
        if not receipt.exists():write_private(receipt,result)
    return result
def main():
    from bsv_hq_release_worker import policy as original_policy
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--policy",type=Path,required=True);p.add_argument("--evidence",type=Path,required=True)
    p.add_argument("--draft-id",required=True);p.add_argument("--approval",type=Path)
    args=p.parse_args()
    if os.geteuid()!=0 or not re.fullmatch(r"[a-f0-9]{32}",args.draft_id):raise SystemExit("trusted operator and draft ID required")
    os.umask(0o077)
    policy=original_policy(args.policy)
    if policy.get("upm_copy_enabled") is not True or policy.get("upm_shared_worker_lock_verified") is not True:raise SystemExit("UPM not authorized; verify sole writer and shared lock after P00")
    if policy.get("status")!="APPROVED_PRODUCTION_CATALOG":raise SystemExit("production policy required")
    approvals=private_dir(policy["approval_dir"]);outdir=private_dir(args.evidence)
    fd=os.open(approvals/".worker.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"r+") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        result=apply(policy,args.draft_id,outdir,args.approval) if args.approval else prepare(policy,args.draft_id,outdir)
        print(json.dumps(result,ensure_ascii=False))
        if result["status"].endswith("HTTPS_PENDING"):raise SystemExit(3)
if __name__=="__main__":main()
