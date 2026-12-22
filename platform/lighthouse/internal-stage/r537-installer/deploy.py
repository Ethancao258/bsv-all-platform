"""R5.3.3 guarded internal-stage installer."""
import os,sys,json,tempfile,fcntl,shutil
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import engine as e
from approval import authorize
from recovery import recover_policy,recover_transaction
ROOT=Path(__file__).resolve().parent

def verify_installed(m,live,spec,verify=None,health=None):
 if m['code_digest']!=spec['request']['target_digest']:return False
 for rel,h in m['files'].items():
  actual=verify(rel) if verify else e.sha(e.trusted(e.safe(live,rel)))
  e.need(actual==h,'installed drift '+rel)
 (health or e.health)('R5-L1')
 return True

def main():
 e.need(os.geteuid()==0 and len(sys.argv)==4 and sys.argv[1:]==['--install','--approve-scope','BSV-R5.3.7-L1-OPERATIONS'],'root --install required')
 os.umask(0o077)
 live=e.LIVE.resolve(strict=True)
 e.need(e.LIVE==Path('/opt/bsv-all-internal-stage/current/src') and live.is_relative_to(Path('/opt/bsv-all-internal-stage').resolve()) and live.name=='src','release path changed')
 e.trusted(e.LOCK,True)
 e.STATE.mkdir(mode=0o700,exist_ok=True)
 e.need(e.STATE.resolve()==e.STATE and e.STATE.stat().st_uid==0 and not e.STATE.stat().st_mode&0o077,'unsafe state')
 with e.LOCK.open('r+') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  recover_transaction(live)
  recover_policy()
  e.idle()
  raw=e.trusted(e.MAN,True); m=json.loads(raw)
  e.need(e.digest(m['files'])==m['code_digest'],'manifest corrupt')
  s=e.SPEC
  if verify_installed(m,live,s):print('ALREADY_INSTALLED_VERIFIED');return
  e.need(m['code_digest']==s['request']['base_digest'],'unknown baseline')
  e.manifest(live)
  changes={k:e.trusted(e.safe(ROOT/'payload',k)) for k in s['changed_files']}
  expected={k:s['registered_drift'].get(k,h) for k,h in m['files'].items()}
  expected.update(s['before_files'])
  for k,h in expected.items():
   p=e.safe(live,k)
   e.need((e.sha(e.trusted(p)) if p.exists() else None)==h,'preimage '+k)
  for k,b in changes.items():
   if k.endswith('.py'):compile(b,k,'exec')
  r3=e.load_vendor()
  flags=e.inspect_runtime(r3,live)
  info=e.dbcheck()
  blockers=['RUNTIME_'+x for x in flags]
  try:pg=e.pgcheck(info)
  except Exception:pg='READER_UNAVAILABLE'
  deferred=[]
  if pg!='MATCH':deferred.append('PG_'+pg)
  if not info['map_match']:deferred.append('MAP_REVIEW_REQUIRED')
  if not info['sale_ready']:deferred.append('APPROVED_SALE_PROJECTION_REQUIRED')
  if info['missing_stores']:deferred.append('SALE_STORE_PROJECTION_INCOMPLETE')
  print(json.dumps({'level':'L1_READ_ONLY','deferred_L2':deferred,'map_status':info['map_status'],'approval_request':s['request']}),flush=True)
  try:e.gate(info)
  except RuntimeError as ex:blockers.append(str(ex))
  if blockers:
   print(json.dumps({'status':'BLOCKED','blockers':blockers,'business_files_written':False},ensure_ascii=False),flush=True)
   sys.exit(3)
  e.need(shutil.disk_usage(e.STATE).free>e.DBPATH.stat().st_size*2+268435456,'insufficient disk')
  with tempfile.TemporaryDirectory(prefix='r533-test-',dir=e.STATE) as tmp:
   dest=Path(tmp)/'src';dest.mkdir()
   originals={k:e.trusted(e.safe(live,k)) for k in m['files']}
   r3.dependencies(live,originals)
   # POS tests require the existing layout and resource files as well.
   pos=live/'services/api/bsv1'
   for p in pos.rglob('*'):
    if p.is_file() and not p.is_symlink() and p.suffix in ('.py','.json','.xlsx','.html','.js','.css','.svg') and '__pycache__' not in p.parts:
     rel=p.relative_to(live).as_posix()
     originals.setdefault(rel,e.trusted(p))
   for k,b in {**originals,**changes}.items():
    p=e.safe(dest,k);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
   print(json.dumps({'isolated_tests':e.tests(r3,dest)}),flush=True)
  e.health()
  backup=Path(tempfile.mkdtemp(prefix='r536-',dir=e.STATE))/'backup'
  with authorize(m,changes):
   result=e.transaction(live,changes,expected,raw,m,backup)
  print(json.dumps({'status':'L1_READ_ONLY_INSTALLED','digest':result,'backup':str(backup),'external_payments':'NOT_ENABLED'},ensure_ascii=False),flush=True)
if __name__=='__main__':
 try:main()
 except Exception as ex:
  print('BLOCKED',type(ex).__name__,str(ex)[:400],flush=True);sys.exit(2)
