"""Operational closeout: no business writes, no credential output.
Run as root with existing service venv, after one genuinely approved web publish.
'backup' is independently usable even before first publication.
"""
import hashlib,json,os,re,secrets,subprocess,sys,time,datetime,fcntl
from pathlib import Path
from html.parser import HTMLParser
from html import unescape
from urllib.parse import urlencode
from urllib.request import Request,build_opener,HTTPCookieProcessor,HTTPRedirectHandler
from urllib.error import HTTPError,URLError
from http.cookiejar import CookieJar
ROOT=Path("/var/backups/bsv-recipe-closeout")
SOCK="/var/lib/bsv-all-internal-stage/postgres"
BIN="/usr/lib/postgresql/17/bin/"
DBS=("bsv_all_prod","bsv_identity_isolated_internal")
UNIT="bsv-recipe-desk.service"
BASE="https://admin.bsvm.cn/recipes/"
STORES=("BSVM","BSVS","BSVT","BSVF")
PY="/opt/bsv-all-internal-stage/current/identity/bin/python"
def pg(name,*args,**kw):
    return subprocess.run(["runuser","-u","bsvint-postgres","--",BIN+name,"-h",SOCK,"-p","18764",*args],check=True,**kw)
def rows(db):
    code="""import psycopg,json,sys
with psycopg.connect(host=sys.argv[1],port=18764,dbname=sys.argv[2],user='bsvint-postgres',connect_timeout=5) as c,c.cursor() as q:
 q.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
 out={}
 for t,k in [('recipe_desk_revision','revision_id'),('recipe_desk_draft_snapshot','draft_id')]:
  q.execute('SELECT to_jsonb(x) FROM catalog.'+t+' x ORDER BY '+k)
  out[t]=[x[0] for x in q.fetchall()]
 print(json.dumps(out,ensure_ascii=False,default=str))"""
    return json.loads(subprocess.check_output(["runuser","-u","bsvint-postgres","--",PY,"-c",code,SOCK,db]))
def verify_identity(db):
    code="""import psycopg,json,sys
with psycopg.connect(host=sys.argv[1],port=18764,dbname=sys.argv[2],user='bsvint-postgres',connect_timeout=5) as c,c.cursor() as q:
 out={}
 for t in ('bsv_identity_isolated_users','bsv_identity_auth_links','bsv_identity_grants'):
  q.execute('SELECT count(*) FROM public.'+t)
  out[t]=q.fetchone()[0]
 print(json.dumps(out))"""
    return json.loads(subprocess.check_output(["runuser","-u","bsvint-postgres","--",PY,"-c",code,SOCK,db]))
def sha(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def save(path,obj):
    with path.open("x",encoding="utf-8") as f:
        json.dump(obj,f,ensure_ascii=False,indent=2,default=str);f.flush();os.fsync(f.fileno())
def canonical(x):return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"))
def subset(before,after):
    for table,key in (("recipe_desk_revision","revision_id"),("recipe_desk_draft_snapshot","draft_id")):
        actual={str(r[key]):canonical(r) for r in after[table]}
        if any(actual.get(str(r[key]))!=canonical(r) for r in before[table]):raise RuntimeError("RESTORE_CONTENT_MISMATCH_"+table)
def backup(before=None,verify=False):
    ROOT.mkdir(mode=0o700,exist_ok=True)
    if ROOT.is_symlink() or ROOT.stat().st_uid!=0 or ROOT.stat().st_mode&0o077:raise RuntimeError("BACKUP_DIRECTORY_NOT_PRIVATE")
    disk=os.statvfs(ROOT)
    if disk.f_bavail*disk.f_frsize<1024**3:raise RuntimeError("BACKUP_FREE_SPACE_LOW")
    folder=ROOT/(datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-"+secrets.token_hex(4))
    folder.mkdir(mode=0o700)
    report={"format":"BSV_RECIPE_CLOSEOUT_V1","files":{},"restored":{}}
    for db in DBS:
        path=folder/(db+".dump")
        with path.open("xb") as f:
            pg("pg_dump","-d",db,"-Fc","-Z","6",stdout=f);f.flush();os.fsync(f.fileno())
        # pg_restore list reads private file as root, no permissive temporary copies.
        subprocess.run([BIN+"pg_restore","-l",str(path)],stdout=subprocess.DEVNULL,check=True)
        report["files"][db]={"bytes":path.stat().st_size,"sha256":sha(path)}
        if verify:
            tmp="bsv_closeout_"+secrets.token_hex(8)
            pg("createdb","-T","template0",tmp)
            try:
                with path.open("rb") as f:pg("pg_restore","-d",tmp,"--no-owner","--no-acl","--exit-on-error",stdin=f)
                if db=="bsv_all_prod":
                    restored=rows(tmp)
                    if before is not None:subset(before,restored)
                    save(folder/"restored-recipe-inputs.json",restored)
                    report["restored"][db]={k:len(v) for k,v in restored.items()}
                else:report["restored"][db]=verify_identity(tmp)
            finally:pg("dropdb",tmp)
    save(folder/"manifest.json",report)
    print("BACKUP_OK",str(folder),json.dumps(report,ensure_ascii=False))
    # No deletion of backups; retention/off-host replication must be managed separately.
    return folder
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def client():return build_opener(HTTPCookieProcessor(CookieJar()),NoRedirect())
def req(c,path="",data=None):
    payload=urlencode(data).encode() if data is not None else None
    h={"Origin":"https://admin.bsvm.cn","Referer":BASE,"Sec-Fetch-Site":"same-origin","Content-Type":"application/x-www-form-urlencoded"} if payload is not None else {}
    try:
        with c.open(Request(BASE+path,data=payload,headers=h),timeout=20) as response:return response.status,response.read().decode(),response.headers
    except HTTPError as e:return e.code,e.read().decode(),e.headers
def login(name,password):
    c=client();st,body,h=req(c)
    if st!=200 or h.get("WWW-Authenticate"):raise RuntimeError("FORM_UNAVAILABLE")
    token=unescape(re.search(r"name='csrf' value='([^']+)'",body).group(1))
    st,_,h=req(c,"login",{"csrf":token,"username":name,"password":password,"next":"/recipes/"})
    if st!=303:raise RuntimeError("LOGIN_FAILED_"+name)
    return c
class Pre(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.depth=0;self.content=[];self.parts=[]
    def handle_starttag(self,tag,attrs):
        if tag=="pre":self.depth+=1;self.parts=[]
    def handle_endtag(self,tag):
        if tag=="pre" and self.depth:self.depth-=1;self.content.append("".join(self.parts))
    def handle_data(self,data):
        if self.depth:self.parts.append(data)
def readback(expected):
    staff=login("staff1",json.loads(Path("/etc/bsv-staff1-credentials.json").read_text())["password"])
    admin=login("reviewer1",json.loads(Path("/etc/bsv-recipe-desk/form-admin.json").read_text())["password"])
    st,body,_=req(admin,"manage/?export=1")
    if st!=200:raise RuntimeError("EXPORT_FAILED")
    exported=json.loads(body)
    subset(expected,exported)
    if req(staff,"manage/?export=1")[0]!=403 or req(staff,"manage/")[0]!=403:raise RuntimeError("STAFF_ADMIN_SCOPE")
    # Verify newest actual approved revision for each product; do not use draft as production.
    latest={}
    for row in expected["recipe_desk_revision"]:latest[row["product_id"]]=row
    if not latest:raise RuntimeError("NEED_REAL_APPROVED_PUBLICATION")
    if not expected["recipe_desk_draft_snapshot"]:raise RuntimeError("NEED_REAL_DRAFT")
    for ref,row in latest.items():
        for store in STORES:
            st,body,_=req(staff,"?"+urlencode({"id":ref,"store":store}))
            if st!=200:raise RuntimeError("DETAIL_FAILED_"+ref+"_"+store)
            p=Pre();p.feed(body)
            if "总部已发布营业制作说明 · V"+str(row["revision_id"]) not in body or row["instructions"] not in p.content:
                raise RuntimeError("PUBLISHED_READBACK_FAILED_"+ref+"_"+store)
            note=row["store_notes"].get(store)
            if note and note not in p.content:raise RuntimeError("STORE_NOTE_FAILED_"+ref+"_"+store)
    print("REAL_PUBLISHED_FOUR_STORE_READBACK_OK",len(latest),"DRAFTS",len(expected["recipe_desk_draft_snapshot"]))
def main():
    if os.geteuid()!=0:raise RuntimeError("ROOT_REQUIRED")
    os.umask(0o077)
    with open("/run/lock/bsv-recipe-closeout.lock","a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        cmd=sys.argv[1] if len(sys.argv)>1 else ""
        if cmd=="backup":backup();return
        if cmd not in ("verify","verify-restart"):raise RuntimeError("USE_verify_OR_verify-restart_OR_backup")
        before=rows(DBS[0])
        if not before["recipe_desk_revision"] or not before["recipe_desk_draft_snapshot"]:raise RuntimeError("NEED_REAL_APPROVED_WEB_SAVE_FIRST")
        readback(before)
        backup(before,verify=True)
        if cmd=="verify-restart":
            # Only run this mode during the approved maintenance window.
            subprocess.run(["systemctl","restart",UNIT],check=True)
            for _ in range(20):
                try:
                    st,_,_=req(client())
                    if st==200:break
                except (URLError,TimeoutError):pass
                time.sleep(1)
            else:raise RuntimeError("SERVICE_NOT_READY")
            subset(before,rows(DBS[0]));readback(before)
            print("REAL_EXISTING_RECIPE_BATCH_ENTRY_TECHNICAL_GATE_PASSED")
        else:print("READBACK_AND_RESTORE_OK_RESTART_NOT_TESTED")
if __name__=="__main__":main()
