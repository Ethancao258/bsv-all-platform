"""R5 guarded internal-stage integration. No business approval or payment activation."""
import contextlib,datetime,fcntl,hashlib,importlib.util,json,os,re,shutil,stat,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent
V=ROOT/'vendor/r3'
LIVE=Path('/opt/bsv-all-internal-stage/current/src')
STATE=Path('/root/bsv-pos-r5')
MAN=Path('/etc/bsv-hq-catalog/code-manifest.json')
POL=Path('/opt/bsv-all-internal-stage/config/catalog-release-policy.json')
EXE=Path('/usr/local/lib/bsv/catalog_release_executor.py')
LOCK=Path('/root/bsv-upm76-stage-heft7jq0/activation.lock')
DBPATH=Path('/var/lib/bsv-all-internal-stage/pos/synthetic.sqlite3')
TIMER='bsv-catalog-release.timer'
UNITS=['bsv-all-internal-stage@'+x+'.service' for x in ('ingress','identity','pos')]
BASE_DIGEST='2ee0c12891a807a5ccd6d5d3b649741d6b7b59c6ce4a56b7130cfe9e7e45aa22'
EXE_SHA='cc3ba27dc70a8ad9725b1cf13de260c4e4d49113c74700ea05a3ee5d5eb50f12'
APPROVAL='0b1540ad4a381adfea61ad811717f83e9bd6e2cb'
WEB='apps/store-console/bsv1/'
DRIFT={WEB+'app.js':'9296ec8e84d4acac183855ce91879baf65276d2303668597cf7fba0a99fcde27',
       WEB+'style.css':'a3f015a71f5e2d3a31d74f92b3022ee78ab3392109b08f85190fafebbf9e68b4'}
SHARED={'services/api/bsv1/app.py','services/api/identity/academy_api.py','services/api/identity/knowledge_ui_api.py'}
def need(x,msg):
    if not x:raise RuntimeError(msg)
def sha(b):return hashlib.sha256(b).hexdigest() if b is not None else None
def digest(d):return sha(json.dumps(d,sort_keys=True,separators=(',',':')).encode())
def safe(root,rel):
    p=root/rel
    need(isinstance(rel,str) and not Path(rel).is_absolute() and '..' not in Path(rel).parts and p.resolve()==p and p.is_relative_to(root),'unsafe path '+str(rel))
    return p
def trusted(p,private=False):
    need(p.is_absolute() and p.resolve()==p,'linked path '+str(p))
    for q in (p,*p.parents):
        s=q.lstat();need(s.st_uid==0 and not s.st_mode&0o022 and not q.is_symlink(),'untrusted '+str(q))
        need(not any(x in ('system.posix_acl_access','system.posix_acl_default') for x in os.listxattr(q,follow_symlinks=False)),'ACL '+str(q))
    need(p.is_file() and (not private or not p.stat().st_mode&0o077),'private file required '+str(p))
    return p.read_bytes()
def atomic(p,b,mode=0o644,uid=0,gid=0):
    fd,tmp=tempfile.mkstemp(prefix='.bsv-r5-',dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchown(f.fileno(),uid,gid);os.fchmod(f.fileno(),mode);f.write(b);f.flush();os.fsync(f.fileno())
        os.replace(tmp,p)
        d=os.open(p.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(d)
        finally:os.close(d)
    finally:Path(tmp).unlink(missing_ok=True)
def meta(p):
    s=p.stat();return stat.S_IMODE(s.st_mode),s.st_uid,s.st_gid
def run(*args,timeout=45):
    p=subprocess.run(args,stdin=subprocess.DEVNULL,capture_output=True,timeout=timeout)
    need(p.returncode==0,'command failed '+args[0]+' '+str(p.returncode));return p.stdout
def state(unit):return run('systemctl','show','--value','-p','ActiveState',unit).decode().strip()
def idle():
    unit='bsv-catalog-release.service'
    st=state(unit)
    need(st in ('inactive','failed') and run('systemctl','show','--value','-p','MainPID',unit).strip()==b'0'
         and run('systemctl','show','--value','-p','Type',unit).strip()==b'oneshot','catalog release busy')
    need(not run('systemctl','list-units','--type=service','--state=active,activating,deactivating,reloading','--no-legend','--no-pager','bsv-catalog-release*.service','bsv-catalog-job-*.service','bsv-all-catalog-publisher.service').strip(),'another publisher active')
    need(state('bsv-all-catalog-publisher.timer') in ('inactive','failed'),'alternate publisher active')
def manifest(live):
    raw=trusted(MAN,True);m=json.loads(raw);files=m['files']
    need(m['code_digest']==BASE_DIGEST and digest(files)==BASE_DIGEST,'manifest changed; new baseline required')
    need(sha(trusted(EXE,True))==EXE_SHA,'catalog executor changed')
    need(str(EXE) in run('systemctl','show','--value','-p','ExecStart','bsv-catalog-release.service').decode(),'catalog executor service differs')
    policy=json.loads(trusted(POL,True));exp=datetime.datetime.fromisoformat(policy['expires_at'])
    need(policy.get('approved_git_sha')==APPROVAL,'catalog approval baseline changed')
    need(policy.get('status')=='APPROVED_PRODUCTION_CATALOG' and re.fullmatch(r'[0-9a-f]{40}',str(policy.get('approved_git_sha',''))) and policy.get('approval_ref') and policy.get('legal_entity')=='BSV_ALL' and exp.tzinfo and exp>datetime.datetime.now(datetime.timezone.utc),'catalog policy invalid or expired')
    for rel,h in files.items():
        actual=sha(trusted(safe(live,rel)))
        need(actual==h or actual==SPEC['registered_drift'].get(rel),'registered source drift '+rel)
    return raw,m
def load_vendor():
    spec=importlib.util.spec_from_file_location('r3prepare',V/'prepare.py')
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod
SPEC=json.loads((ROOT/'manifest.json').read_text())
# Map geometry is available for three stores. Fuminjie may log in and
# perform non-map work without a fabricated layout.
MAP_STORES=frozenset(('BSVM','BSVS','BSVT'))
SALE_STORES=MAP_STORES|{'BSVF'}
LEVEL='services/api/bsv1/r5_level.py' 
def foundation():return True
def pgcheck(info):
    # Use the local catalog reader in a short-lived, unprivileged process.
    pid=int(run('systemctl','show','--value','-p','MainPID',UNITS[1]))
    need(pid>1,'identity inactive')
    proc=Path('/proc')/str(pid)
    user=proc.stat()
    need(user.st_uid!=0,'identity must be unprivileged')
    dsn=next((v.partition(b'=')[2] for v in (proc/'environ').read_bytes().split(bytes(1))
              if v.startswith(b'BSV_HQ_CATALOG_READ_DB_URL=')),None)
    if not dsn:return 'NO_READER'
    code="""import sys,json,psycopg,urllib.parse
url=sys.stdin.read().strip().replace('postgresql+psycopg://','postgresql://',1)
u=urllib.parse.urlsplit(url)
if u.hostname not in ('localhost','127.0.0.1','::1') or u.path!='/bsv_all_prod' or set(urllib.parse.parse_qs(u.query))-{'sslmode','connect_timeout','application_name'}:sys.exit(3)
with psycopg.connect(url,connect_timeout=4,options='-c default_transaction_read_only=on -c statement_timeout=4000') as db:
 with db.cursor() as c:
  c.execute("SELECT release_id::text,source_sha256,items,status FROM catalog.sale_release WHERE status IN ('ACTIVE','PENDING_PROJECTION') LIMIT 2")
  rows=c.fetchall()
  if len(rows)!=1 or rows[0][3]!='ACTIVE':sys.exit(4)
  rid,source,items,_=rows[0]
  if not items or rid!=sys.argv[1] or source.strip()!=sys.argv[2]:sys.exit(5)
  import hashlib
  if hashlib.sha256(json.dumps({k:v['price_cents'] for k,v in items.items()},sort_keys=True,separators=(',',':')).encode()).hexdigest()!=sys.argv[3]:sys.exit(6)
"""
    q=subprocess.run(['/opt/bsv-all-internal-stage/current/identity/bin/python','-IB','-c',code,info['release'],info['source'],info['price_hash']],input=dsn,timeout=12,capture_output=True,cwd='/',env={'PATH':'/usr/bin:/bin'},user=user.st_uid,group=user.st_gid,extra_groups=[])
    return {0:'MATCH',3:'INVALID_READER',4:'NO_UNIQUE_ACTIVE',5:'VERSION_MISMATCH',6:'PRICE_MISMATCH'}.get(q.returncode,'CHECK_READER_DRIVER_OR_GRANT')
def inspect_runtime(r3,live):
    r3.runtime_probe(live)
    pid=int(run('systemctl','show','--value','-p','MainPID',UNITS[-1]))
    env=dict(x.split(b'=',1) for x in (Path('/proc')/str(pid)/'environ').read_bytes().split(bytes(1)) if b'=' in x)
    need(env.get(b'BSV_DB_PATH')==os.fsencode(DBPATH),'different POS database')
    flags=[]
    if env.get(b'BSV_CATALOG_READ_SOURCE')!=b'postgres' or not env.get(b'BSV_DB_URL') or env.get(b'BSV_CATALOG_LIVE')!=b'1' or env.get(b'BSV_APP_ENV') not in (b'staging',b'production'):
        if not foundation():flags.append('CATALOG_PG_MODE')
    if sha(safe(live,'services/api/identity/requirements.lock').read_bytes())!=sha((ROOT/'evidence/identity-requirements.lock').read_bytes()):flags.append('IDENTITY_DEPENDENCY_DRIFT')
    return flags+[key for key in ('BSV_POS_INTERNAL_STAGE','BSV_POS_IDENTITY_REQUIRED','BSV_POS_DEVICE_REQUIRED','BSV_POS_LIVE') if env.get(key.encode())!=b'1' and not (foundation() and key=='BSV_POS_LIVE')]
def dbcheck():
    from contextlib import closing
    import sqlite3
    db=DBPATH
    need(db.is_file() and not db.is_symlink(),'database missing')
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True,timeout=5)) as c:
        c.execute('pragma query_only=on')
        need(c.execute('pragma quick_check').fetchone()[0]=='ok','database integrity')
        need(c.execute('pragma user_version').fetchone()[0]==28,'schema mismatch')
        need(c.execute("select 1 from bsv_platform_identity where profile='BSV_ONE_CANONICAL_V1'").fetchone(),'database identity')
        n=c.execute("select count(*) from visits where status='OPEN'").fetchone()[0]
        row=c.execute('select summary_json,source_sha from bsv_v9_sync where one=1').fetchone()
        s=json.loads(row[0]) if row else {}
        prices=dict(c.execute('SELECT id,price_cents FROM bsv_products WHERE demo_only=0 AND sale_enabled=1'))
        maps=dict(c.execute('SELECT store_id,content_sha FROM store_layout_data'))
        return {'open_visits':n,'price_hash':digest(prices),'map_match':all(maps.get(k)==v for k,v in SPEC['layouts'].items()),'map_status':{k:('MATCH' if maps.get(k)==v else 'MISSING' if k not in maps else 'DIFFERENT') for k,v in SPEC['layouts'].items()}|{'BSVF':'NOT_REQUIRED'},'release':str(s.get('sale_release_id') or ''),'source':str(row[1] if row else ''),'missing_stores':sorted(SALE_STORES-set(s.get('store_ids') or [])),'sale_ready':bool(s.get('sale_release_id') and s.get('sale_projection_ready') is True)}
def gate(info):
    need(info['open_visits']==0,'open visits: finish real orders before switching')
    if foundation():
        need(not info['sale_ready'] and not info['release'],'existing sales must not be disabled')
        return
    need(info['map_match'],'map mismatch')
    need(not info['missing_stores'],'store projection incomplete')
    need(info['sale_ready'],'approved sale projection required')
def tests(r3,dest):
    # Exercise the candidate's actual level. For L1, separately exercise the L2 payload in a disposable copy.
    if foundation():
        results=r3.test(dest,['foundation'])
        results+=r3.test(dest,['r537_operations'])
        with tempfile.TemporaryDirectory() as td:
            full=Path(td)/'src';shutil.copytree(dest,full)
            shutil.copyfile(ROOT/'l2'/LEVEL,full/LEVEL)
            results+=r3.test(full)
    else:results=r3.test(dest)
    for rel in sorted(k for k in SPEC['changed_files'] if k.endswith('.js')):
        run('node','--check',str(safe(dest,rel)))
    return results
def health(version=None):
    import http.client,time
    checks=[(18762,'/api/health',(200,)),(18760,'/pos',(200,)),(18760,'/api/v1/knowledge/context',(200,401,403))]
    if version:checks.extend([(18760,'/api/bootstrap',(200,)),(18760,'/hq-assets/catalog.js',(200,))])
    for port,path,allowed in checks:
        for i in range(15):
            try:
                c=http.client.HTTPConnection('127.0.0.1',port,timeout=3)
                try:
                    c.request('GET',path,headers={'Host':'admin.bsvm.cn','X-Forwarded-Proto':'https'});r=c.getresponse()
                    need(r.status in allowed,'health '+path)
                    body=r.read(1024*1024)
                    if path=='/api/bootstrap':
                        data=json.loads(body)
                        need(data['version']==version and data.get('device_required') is True,'wrong POS release')
                        if version=='R5-L2':need({x['id'] for x in data['stores'] if x['layout_ready']} >= MAP_STORES,'maps unavailable')
                        else:need(data.get('r5_read_only') is True,'L1 sales not disabled')
                    if path=='/hq-assets/catalog.js':need(b'productWorkspaceId' in body and b'approved_price_cents' in body,'HQ missing')
                finally:c.close()
                break
            except Exception:
                if i==14:raise
                time.sleep(1)
def validate_restore(live,backup):
    j=json.loads((backup/'journal.json').read_text())
    # Refuse to overwrite any subsequent release or unknown bytes.
    for rel,item in j['files'].items():
        p=safe(live,rel);now=sha(p.read_bytes()) if p.exists() else None
        need(now in (item['before'],item['after']),'rollback drift '+rel)
    current=sha(trusted(MAN,True))
    need(current in (j['manifest_before'],j['manifest_after']),'manifest rollback drift')
    for rel,item in j['files'].items():
        if item['before'] is not None:
            need(sha(safe(backup/'files',rel).read_bytes())==item['before'],'backup corrupt')
    need(sha((backup/'manifest.before').read_bytes())==j['manifest_before'],'manifest backup corrupt')
    return j
def restore(live,backup):
    j=validate_restore(live,backup)
    for rel,item in j['files'].items():
        p=safe(live,rel)
        if item['before'] is None:
            if p.exists():p.unlink()
        else:
            data=(backup/'files'/rel).read_bytes();need(sha(data)==item['before'],'backup corrupt')
            atomic(p,data,*item['meta'])
    b=(backup/'manifest.before').read_bytes();need(sha(b)==j['manifest_before'],'manifest backup corrupt')
    atomic(MAN,b,*j['manifest_meta'])
def valid_expiry(value):
    try:return datetime.datetime.fromisoformat(value.replace('Z','+00:00'))>datetime.datetime.now(datetime.timezone.utc)
    except (TypeError,ValueError,AttributeError):return False
def release_authorized(m,changes):
    # The existing menu approval does not authorize these code changes.
    # Accept only an explicit code-release attestation from the trusted policy.
    policy=json.loads(trusted(POL,True))
    hashes={k:sha(v) for k,v in changes.items()}
    need(hashes==SPEC['changed_files'] and digest(hashes)==SPEC['request']['changes_digest'],'change digest mismatch')
    target=dict(m['files'])
    # Record explicitly reviewed live preimages without modifying those files.
    target.update(SPEC.get('registered_drift',{}))
    for rel,b in changes.items():
        target[rel]=sha(b)
    grant=policy.get('code_release',{})
    need(isinstance(grant,dict) and grant.get('status')=='APPROVED_CODE_RELEASE'
         and grant.get('package_sha256')==os.environ.get('BSV_R537_PACKAGE_SHA256')
         and grant.get('base_digest')==m['code_digest']
         and grant.get('target_digest')==digest(target)
         and grant.get('changes_digest')==digest({r:sha(b) for r,b in changes.items()})
         and grant.get('scope')==SPEC['request']['scope']
         and grant.get('git_sha')==SPEC['request']['git_sha']
         and grant.get('legal_entity')=='BSV_ALL' and grant.get('approved_by')
         and valid_expiry(grant.get('expires_at'))
         and re.fullmatch(r'[0-9a-f]{40}',str(grant.get('git_sha','')))
         and grant.get('approval_ref') and grant.get('approval_ref')!=policy.get('approval_ref'),
         'independent code release approval required; existing menu approval is insufficient')
def transaction(live,changes,expected,raw,m,backup):
    """Caller holds shared release lock and has checked policy, service identity and DB."""
    need(sha(trusted(MAN,True))==sha(raw),'manifest changed')
    for rel,h in expected.items():
        p=safe(live,rel);need((sha(p.read_bytes()) if p.exists() else None)==h,'source changed '+rel)
    backup.mkdir(mode=0o700)
    files={};newfiles=dict(m['files'])
    # The registered live variants are retained and become the new manifest
    # preimages. They are not included in `changes` and are never written.
    newfiles.update(SPEC.get('registered_drift',{}))
    for rel,b in changes.items():
        p=safe(live,rel);old=p.read_bytes() if p.exists() else None
        md=meta(p) if old is not None else (0o644,0,0)
        if old is not None:
            dest=backup/'files'/rel;dest.parent.mkdir(parents=True,exist_ok=True);atomic(dest,old,0o600)
        files[rel]={'before':sha(old),'after':sha(b),'meta':md}
        newfiles[rel]=sha(b)
    new=dict(m,files=newfiles,file_count=len(newfiles),code_digest=digest(newfiles),
             computed_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),note='BSV ALL R5.3.7 L1 operations candidate')
    newraw=(json.dumps(new,ensure_ascii=False,indent=2)+'\n').encode()
    j={'files':files,'manifest_before':sha(raw),'manifest_after':sha(newraw),'manifest_meta':meta(MAN)}
    atomic(backup/'manifest.before',raw,0o600)
    atomic(backup/'journal.json',json.dumps(j,indent=2).encode(),0o600)
    timer_before=state(TIMER);need(timer_before in ('active','inactive'),'catalog timer transitional');idle()
    unit_before={u:state(u) for u in UNITS}
    need(all(v=='active' for v in unit_before.values()),'service not active')
    atomic(backup/'pending.json',json.dumps({'live':str(live),'timer':timer_before,'units':unit_before}).encode(),0o600)
    stopped=[];touched=False
    try:
        if timer_before=='active':run('systemctl','stop',TIMER)
        idle();manifest(live);need(trusted(MAN,True)==raw,'manifest changed');dbcheck_info=dbcheck();gate(dbcheck_info)
        if not foundation():need(pgcheck(dbcheck_info)=='MATCH','PG projection changed')
        release_authorized(m,changes)
        for u in UNITS:
            need(state(u)=='active','service not active '+u)
            run('systemctl','stop',u);stopped.append(u)
        idle();after_stop=dbcheck();gate(after_stop)
        need(after_stop==dbcheck_info,'projection changed during service drain')
        # SQLite online backup includes committed WAL pages. Never restore it
        # automatically over newer orders.
        import sqlite3
        dbpath=DBPATH
        with contextlib.closing(sqlite3.connect(dbpath.as_uri()+'?mode=ro',uri=True)) as src, contextlib.closing(sqlite3.connect(backup/'orders-before.sqlite3')) as dst:
            src.backup(dst)
            need(dst.execute('pragma integrity_check').fetchone()[0]=='ok','backup integrity')
        for rel,h in expected.items():
            p=safe(live,rel);need((sha(p.read_bytes()) if p.exists() else None)==h,'source changed '+rel)
        validate_restore(live,backup)
        release_authorized(m,changes)
        for rel,b in changes.items():
            p=safe(live,rel);p.parent.mkdir(mode=0o755,parents=True,exist_ok=True);touched=True
            atomic(p,b,*files[rel]['meta'])
        atomic(MAN,newraw,*j['manifest_meta'])
        validate_restore(live,backup)
        need(trusted(MAN,True)==newraw and all(sha(safe(live,k).read_bytes())==sha(v) for k,v in changes.items()),'write verification')
        for u in reversed(UNITS):run('systemctl','start',u)
        health('R5-L1' if foundation() else 'R5-L2')
        fresh=dbcheck()
        need((foundation() or fresh['map_match']) and fresh['price_hash']==after_stop['price_hash'] and fresh['release']==after_stop['release'],'post-start data drift')
    except BaseException:
        if touched:
            # Never rewrite code while a service can still be running.
            for u in UNITS:run('systemctl','stop',u)
            if dbcheck()['open_visits']:
                for u in reversed(UNITS):run('systemctl','start',u)
                raise RuntimeError('new visits detected; preserve current version and reconcile')
            restore(live,backup)
            for u in reversed(UNITS):run('systemctl','start',u)
            health()
        else:
            for u in reversed(UNITS):
                if unit_before[u]=='active':run('systemctl','start',u)
        raise
    finally:
        if timer_before=='active':run('systemctl','start',TIMER)
    (backup/'pending.json').unlink()
    return new['code_digest']
