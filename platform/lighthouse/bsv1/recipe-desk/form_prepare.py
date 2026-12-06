"""Prepare form auth from currently running service accounts, never print secrets."""
import json,os,secrets,hashlib,hmac,sys
from pathlib import Path
import subprocess
import recipe_desk as desk
ROOT=Path("/etc/bsv-recipe-desk")
def write(path,obj):
    tmp=path.with_name(path.name+".tmp")
    fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w") as f:f.write(obj);f.flush();os.fsync(f.fileno())
    os.replace(tmp,path)
def main():
    pid=subprocess.check_output(["systemctl","show","-p","MainPID","--value","bsv-recipe-desk.service"],text=True).strip()
    assert pid.isdigit() and int(pid)>1
    env=dict(x.split(b"=",1) for x in Path("/proc/"+pid+"/environ").read_bytes().split(b"\0") if b"=" in x)
    current=json.loads(env[b"BSV_RECIPE_ACCOUNTS"])
    read=current["read"] if isinstance(current["read"],list) else [current["read"]]
    adm=current["admin"] if isinstance(current["admin"],list) else [current["admin"]]
    staff=json.loads(Path("/etc/bsv-staff1-credentials.json").read_text())["password"]
    def matches(info,pw):
        return hmac.compare_digest(hashlib.scrypt(pw.encode(),salt=bytes.fromhex(info["salt"]),n=16384,r=8,p=1),bytes.fromhex(info["hash"]))
    found=[x for x in read if x["username"]=="staff1" and matches(x,staff)]
    if len(found)!=1:raise SystemExit("STAFF1_EXISTING_CREDENTIAL_NOT_VERIFIED")
    if any(matches(x,staff) for x in adm):raise SystemExit("STAFF_ADMIN_PASSWORD_COLLISION")
    # Do not promote the old shared reviewer1. Generate a new recipe-only admin secret.
    path=ROOT/"form-admin.json"
    if path.exists():
        new=json.loads(path.read_text())["password"]
    else:
        new=secrets.token_urlsafe(24)
        write(path,json.dumps({"username":"reviewer1","password":new}))
    if any(matches(x,new) for x in read):raise SystemExit("NEW_ADMIN_COLLIDES_WITH_OLD_READER")
    cfg={"staff1":{**found[0],"role":"read"},"reviewer1":{**desk.account("reviewer1",new),"role":"admin"}}
    # Preserve existing separately authenticated recipe-admin as a compatibility alias,
    # only if known credential is distinct from all existing reader credentials.
    old=json.loads((ROOT/"credentials.json").read_text())
    existing=[x for x in adm if x["username"]=="recipe-admin" and matches(x,old["admin_password"])]
    if len(existing)==1 and not any(matches(x,old["admin_password"]) for x in read):
        cfg["recipe-admin"]={**existing[0],"role":"admin"}
    encoded=json.dumps(cfg,separators=(",",":"))
    write(ROOT/"form.env","BSV_RECIPE_FORM_ACCOUNTS='"+encoded+"'\n")
    print("STAFF1_PRESERVED; REVIEWER1_NEW_RECIPE_ADMIN; OLD_SHARED_READER_NOT_PROMOTED")
if __name__=="__main__":main()
