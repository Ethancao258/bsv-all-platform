"""Install only HQ catalog web + paired API on the known production-compatible baseline.
No account edits, no ID allocation, no production publication, no database migration.
Run from fixed SHA archive, as C in approved maintenance window.
"""
import hashlib,os,shutil,subprocess,sys,tempfile,time,json
from pathlib import Path
from urllib.request import urlopen,Request
from urllib.error import HTTPError,URLError
ROOT=Path(__file__).resolve().parents[4]
LIVE=Path("/opt/bsv-all-internal-stage/current/src").resolve()
PY="/opt/bsv-all-internal-stage/current/identity/bin/python"
UNIT="bsv-all-internal-stage@identity.service"
BASELINES={
  "apps/hq-console/identity/catalog.html": "da9a49e5a072180697072d7064a3a93f08fb3ecf",
  "apps/hq-console/identity/catalog.js": "da36fca54dfe8a47ef21d00482d2f3357cf65828",
  "apps/hq-console/identity/catalog.css": "91d74b3ccdf00042451b7d17c96460b5ba00baee",
  "services/api/identity/hq_catalog_api.py": "5bdcd8597c32a3e3d4a7a0c174d31a0e092d09ab",
  "services/api/bsv1/bsv_hq_ids.py": "f4f9308d80e834cb3c1eb694e6eef9abf58a6e5b"
}
def blob(data):return hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
def run(*cmd,**kw):return subprocess.run(cmd,check=True,**kw)
def get(path):
    try:
        with urlopen(Request("https://admin.bsvm.cn"+path,headers={"Cache-Control":"no-cache"}),timeout=12) as x:return x.status,x.read()
    except HTTPError as e:return e.code,e.read()
def health():
    for _ in range(25):
        try:
            status,html=get("/hq/catalog")
            js,jb=get("/hq-assets/catalog.js")
            api,_=get("/api/v1/hq/catalog/status")
            if status==200 and js==200 and api in (401,403) and b'catalogLoginForm' in html and b'entryReadiness' in jb and get("/recipes/")[0]==200:return
        except (URLError,TimeoutError):pass
        time.sleep(1)
    raise RuntimeError("PUBLIC_HTTPS_OR_AUTH_GATE_FAILED")
def main():
    if os.geteuid()!=0:raise PermissionError("root required")
    os.umask(0o077)
    if not LIVE.is_dir():raise RuntimeError("LIVE_SOURCE_MISSING")
    import fcntl
    with open("/run/lock/bsv-hq-catalog-install.lock","a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        run("systemctl","is-active","--quiet",UNIT)
        api=(LIVE/"services/api/identity/api.py").read_text()
        if "install_catalog_routes(app" not in api:raise RuntimeError("CATALOG_ROUTE_NOT_REGISTERED")
        data={}
        for rel,expected in BASELINES.items():
            src=ROOT/rel;dst=LIVE/rel
            if not src.is_file() or not dst.is_file() or dst.is_symlink():raise RuntimeError("MISSING_FILE "+rel)
            old=dst.read_bytes();new=src.read_bytes()
            if blob(old)!=expected:raise RuntimeError("BASELINE_DIFFERS "+rel+" "+blob(old))
            if rel.endswith(".html") and "install_knowledge_ui(app" not in api:
                # This legacy runtime has no knowledge-manager asset route; retain the live Recipe Desk.
                new=new.replace(b'<script defer src="/hq-assets/knowledge-manager.js"></script>',b'')
            if rel.endswith(".py"):compile(new,rel,"exec")
            data[rel]=(old,new)
        if "install_knowledge_ui(app" in api:
            # Existing structured module must already have an asset; never install a half module.
            st,_=get("/hq-assets/knowledge-manager.js")
            if st!=200:raise RuntimeError("KNOWLEDGE_ASSET_DEPENDENCY_MISSING")
        with tempfile.TemporaryDirectory(prefix="bsv-hq-validate-") as tmp:
            js=Path(tmp)/"catalog.js";js.write_bytes(data["apps/hq-console/identity/catalog.js"][1])
            if not shutil.which("node"):raise RuntimeError("NODE_SYNTAX_CHECK_REQUIRED")
            run("node","--check",str(js))
        if sys.argv[1:]!=["--apply"]:
            print("CATALOG_INSTALL_PREFLIGHT_OK_NO_CHANGES");return
        backup=Path(tempfile.mkdtemp(prefix="bsv-hq-catalog-backup-",dir="/opt"))
        for rel,(old,new) in data.items():
            q=backup/rel;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(old)
        def replace(rel,raw):
            p=LIVE/rel;st=p.stat();fd,tmp=tempfile.mkstemp(prefix=".catalog-install-",dir=p.parent)
            try:
                with os.fdopen(fd,"wb") as out:out.write(raw);out.flush();os.fsync(out.fileno());os.fchown(out.fileno(),st.st_uid,st.st_gid);os.fchmod(out.fileno(),st.st_mode&0o777)
                os.replace(tmp,p)
            finally:Path(tmp).unlink(missing_ok=True)
        changed=[]
        try:
            for rel,(old,new) in data.items():changed.append(rel);replace(rel,new)
            run("systemctl","restart",UNIT);health()
        except BaseException:
            for rel in reversed(changed):replace(rel,data[rel][0])
            run("systemctl","restart",UNIT)
            print("CATALOG_CODE_ROLLED_BACK",str(backup));raise
        print("CATALOG_OPERATOR_HTTPS_AND_ANONYMOUS_GATE_OK",str(backup))
        print("REAL_ORIGINAL_IDENTITY_LOGIN_AND_RELEASE_NOT_VERIFIED")
if __name__=="__main__":main()
