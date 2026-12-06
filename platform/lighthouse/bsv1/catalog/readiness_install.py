"""One root-run maintenance procedure: read-only ID evidence, offline calculator probe,
configure calculator only after real workbook validation. No identity/grant or business writes.
"""
import fcntl,hashlib,json,os,pwd,subprocess,sys,tempfile,time
from pathlib import Path
from urllib.request import urlopen
from urllib.error import HTTPError,URLError
UNIT="bsv-all-internal-stage@identity.service"
PY="/opt/bsv-all-internal-stage/current/identity/bin/python"
HOME=Path("/opt/bsv-all-internal-stage")
HERE=Path(__file__).resolve().parent
DEST=HOME/"catalog-recalculate-offline-v2.py"
DROP=Path("/etc/systemd/system")/(UNIT+".d")/"95-catalog-offline-recalculate.conf"
BACK=Path("/var/backups/bsv-catalog-readiness")
def run(*cmd,**kw):return subprocess.run(cmd,check=True,**kw)
def environment():
    pid=subprocess.check_output(["systemctl","show","-p","MainPID","--value",UNIT],text=True).strip()
    if not pid.isdigit() or int(pid)<=1:raise RuntimeError("IDENTITY_NOT_RUNNING")
    return {k.decode():v.decode() for k,v in (x.split(b"=",1) for x in Path("/proc/"+pid+"/environ").read_bytes().split(b"\0") if b"=" in x)}
def get(path):
    try:
        with urlopen("https://admin.bsvm.cn"+path,timeout=10) as x:return x.status
    except HTTPError as e:return e.code
def health():
    for _ in range(20):
        try:
            if get("/hq/catalog")==200 and get("/api/v1/hq/catalog/status") in (401,403) and get("/recipes/")==200:return
        except (URLError,TimeoutError):pass
        time.sleep(1)
    raise RuntimeError("PUBLIC_HEALTH_FAILED")
def main():
    if os.geteuid()!=0:raise PermissionError("root required")
    os.umask(0o077)
    with open("/run/lock/bsv-hq-catalog-install.lock","a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        env=environment()
        u=pwd.getpwnam("bsvint-identity")
        BACK.mkdir(mode=0o700,parents=True,exist_ok=True)
        if BACK.is_symlink() or BACK.stat().st_uid!=0 or BACK.stat().st_mode&0o077:raise RuntimeError("PRIVATE_BACKUP_REQUIRED")
        # Copy only the scripts from the pinned archive into root-owned directory accessible to identity.
        work=Path(tempfile.mkdtemp(prefix="bsv-catalog-probe-",dir=str(HOME)))
        work.chmod(0o755)
        for name in ("recalculate-offline-v2.py","readiness_probe.py"):
            p=work/name;p.write_bytes((HERE/name).read_bytes());p.chmod(0o755)
        def child(mode,adapter):
            e={**env,"BSV_HQ_CATALOG_RECALCULATOR":str(adapter),"HOME":u.pw_dir}
            x=run(PY,str(work/"readiness_probe.py"),mode,env=e,user=u.pw_uid,group=u.pw_gid,
                  extra_groups=os.getgrouplist(u.pw_name,u.pw_gid),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=120)
            return json.loads(x.stdout)
        report=child("inventory",work/"recalculate-offline-v2.py")
        path=BACK/("observed-ids-"+str(time.time_ns())+".json")
        with path.open("x",encoding="utf-8") as f:json.dump(report,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        print("ID_EVIDENCE_SAVED",str(path),"ACTIVE_COUNTS",report["active_counts"],"HISTORIC_COUNT",report["database_history_count"],"RESERVED",report["reservation_count"],"OBSERVED",len(report["observed_ids"]),flush=True)
        print("ID_HISTORY_NOT_ATTESTED_NO_MANIFEST_WRITTEN",flush=True)
        result=child("calculate",work/"recalculate-offline-v2.py")
        print(result,flush=True)
        if sys.argv[1:]!=["--apply"]:
            print("CALCULATOR_PROBE_OK_NO_CONFIG_CHANGES");return
        if DROP.exists() or DEST.exists():raise RuntimeError("EXISTING_V2_CONFIG_REVIEW_REQUIRED")
        if env.get("BSV_HQ_CATALOG_RECALCULATOR"):raise RuntimeError("EXISTING_CALCULATOR_CONFIG_REVIEW_REQUIRED")
        DEST.write_bytes((work/"recalculate-offline-v2.py").read_bytes());DEST.chmod(0o755)
        DROP.parent.mkdir(parents=True,exist_ok=True)
        try:
            with DROP.open("x") as f:f.write('[Service]\nEnvironment="BSV_HQ_CATALOG_RECALCULATOR='+str(DEST)+'"\n')
            DROP.chmod(0o644)
            run("systemctl","daemon-reload");run("systemctl","restart",UNIT);health()
            if environment().get("BSV_HQ_CATALOG_RECALCULATOR")!=str(DEST):raise RuntimeError("CONFIG_NOT_ACTIVE")
        except BaseException:
            DROP.unlink(missing_ok=True);DEST.unlink(missing_ok=True)
            run("systemctl","daemon-reload");run("systemctl","restart",UNIT)
            print("CALCULATOR_CONFIG_ROLLED_BACK");raise
        print("OFFLINE_CALCULATOR_CONFIGURED_REAL_COPY_TEST_OK")
        print("ID_ATTESTATION_AND_FORMAL_RELEASE_STILL_REQUIRED")
if __name__=="__main__":
    try:main()
    except subprocess.CalledProcessError as e:
        # Do not disclose env/DSN/raw workbook values. stderr remains private.
        print("READINESS_CHILD_FAILED",e.returncode,"PHASE_FAILED_NO_AUTH_BYPASS",file=sys.stderr);raise SystemExit(2)
