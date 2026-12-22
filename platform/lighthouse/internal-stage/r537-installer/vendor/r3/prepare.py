"""Prepare a private isolated source candidate. Never changes live files or services."""
import argparse,contextlib,hashlib,json,os,shutil,sqlite3,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent
SITE=Path('/opt/bsv-all-internal-stage/current/src')
POS='services/api/bsv1/'
WEB='apps/store-console/bsv1/'
IDENT='services/api/identity/academy_api.py'
GATE='platform/lighthouse/internal-stage/ingress.py'
def sha(b):return hashlib.sha256(b).hexdigest()
def need(x,msg):
    if not x:raise ValueError(msg)
def path(root,rel):
    need(isinstance(rel,str) and not Path(rel).is_absolute() and '..' not in Path(rel).parts,'invalid path')
    p=root/rel
    need(p.resolve().is_relative_to(root.resolve()),'path escape')
    return p
def read(root,rel):
    p=path(root,rel)
    need(p.is_file() and p.resolve()==p,'missing or linked '+rel)
    return p.read_bytes()
def write(root,rel,data):
    p=path(root,rel);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
def runtime_probe(source):
    # Inspect process identity only. Never print environment values or credentials.
    for unit in ('pos','identity','ingress'):
        svc='bsv-all-internal-stage@'+unit+'.service'
        pid=int(subprocess.check_output(['systemctl','show','--value','-p','MainPID',svc],timeout=10))
        need(pid>1,'service unavailable '+unit)
        if unit=='pos':
            proc=Path('/proc')/str(pid)
            need((proc/'cwd').resolve()==source and b'services/api/bsv1/app.py' in (proc/'cmdline').read_bytes(),'POS process/source mismatch')
            env=dict(x.split(b'=',1) for x in (proc/'environ').read_bytes().split(b'\0') if b'=' in x)
            need(b'BSV_DB_PATH' in env,'POS database path not explicitly configured')
            db=Path(os.fsdecode(env[b'BSV_DB_PATH']))
            need(db.is_absolute() and db.is_file(),'POS database unavailable')
            with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True,timeout=5)) as c:
                c.execute('pragma query_only=on')
                need(c.execute('pragma quick_check').fetchone()[0]=='ok','database integrity')
                need(c.execute('pragma user_version').fetchone()[0]==28,'schema mismatch')
                need(c.execute("select 1 from bsv_platform_identity where profile='BSV_ONE_CANONICAL_V1'").fetchone(),'database identity')
    return True

def dependencies(source,originals):
    # Snapshot Python dependencies only, never environment files or database contents.
    for rel in ('integrations','services/api/identity','platform/lighthouse/internal-stage'):
        folder=path(source,rel)
        if not folder.is_dir() or folder.resolve()!=folder:continue
        for directory,dirs,files in os.walk(folder,followlinks=False):
            dirs[:]=[d for d in dirs if not d.startswith('.') and d!='__pycache__' and not (Path(directory)/d).is_symlink()]
            for name in files:
                p=Path(directory)/name
                if p.suffix!='.py' or p.is_symlink():continue
                rel=p.relative_to(source).as_posix()
                if rel not in originals:
                    need(p.stat().st_size<=4*1024*1024,'oversized dependency')
                    originals[rel]=read(source,rel)

def prepare(source,dest,m,changes,transforms):
    # All source checks occur before creating a candidate.
    originals={}
    for rel,h in m['baseline'].items():
        data=read(source,rel)
        need(sha(data)==h,'baseline drift '+rel)
        originals[rel]=data
    dependencies(source,originals)
    for rel,fn in transforms.items():
        originals[rel]=read(source,rel)
        changes[rel]=fn(originals[rel].decode()).encode()
    for rel,data in changes.items():
        if rel not in originals:need(not path(source,rel).exists(),'unexpected existing file '+rel)
        elif rel not in m['baseline'] and rel not in transforms:
            need(originals[rel]==data,'unreviewed existing dependency '+rel)
        if rel.endswith('.py'):compile(data,rel,'exec')
    need(not dest.exists(),'candidate destination already exists')
    dest.mkdir(parents=True,mode=0o700)
    try:
        for rel,data in originals.items():write(dest,rel,data)
        for rel,data in changes.items():write(dest,rel,data)
        return dict(status='SOURCE_CANDIDATE_PREPARED',production_ready=False,
                    source_files=len(originals),changed_files={k:sha(v) for k,v in changes.items()},
                    before_files={k:sha(originals[k]) if k in originals else None for k in changes},
                    baseline_hashes=m['baseline'],
                    live_files_written=False,services_restarted=False,database_written=False)
    except BaseException:
        shutil.rmtree(dest);raise
def test(dest,only=None):
    # Test only the isolated source and synthetic temporary databases.
    with tempfile.TemporaryDirectory(prefix='bsv-r2-test-') as td:
        t=Path(td);shutil.copytree(dest/POS,t/'payload')

        shutil.copytree(ROOT/'onsite/tests',t/'tests',ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copyfile(ROOT/'pay/pay_integration.py',t/'tests/pay_integration.py')
        results=[]
        for n in only or ['search','extended','canonical','http_flow','maps','pay_integration','r537_operations']:
            env={'PATH':'/usr/local/bin:/usr/bin:/bin','PYTHONUTF8':'1','BSV_APP_ENV':'isolated','BSV_MODE':'local'}
            p=subprocess.run([sys.executable,'-B',str(t/'tests'/f'{n}.py')],cwd=t,env=env,capture_output=True,text=True,timeout=90)
            results.append(dict(test=n,exit=p.returncode))
            if p.returncode:raise RuntimeError('isolated test failed: '+n+p.stderr[-500:])
        if only:return results
        for n,args in [('auth_contract',[str(dest/IDENT)]),('media_contract',[str(dest/'services/api/identity/guide_media.py')])]:
            p=subprocess.run([sys.executable,'-B',str(t/'tests'/(n+'.py')),*args],cwd=t,
                env={'PATH':'/usr/local/bin:/usr/bin:/bin','PYTHONUTF8':'1'},capture_output=True,text=True,timeout=30)
            results.append(dict(test=n,exit=p.returncode))
            if p.returncode:raise RuntimeError('isolated test failed: '+n+' '+p.stderr[-300:])
        p=subprocess.run([sys.executable,'-B',str(ROOT/'pay/source/test_pay.py')],
        env={'PATH':'/usr/local/bin:/usr/bin:/bin','PYTHONUTF8':'1'},capture_output=True,text=True,timeout=45)
    results.append(dict(test='pay_sqb_offline',exit=p.returncode))
    if p.returncode:raise RuntimeError('PAY isolated tests failed')
    return results
