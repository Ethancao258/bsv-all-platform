"""Offline fault/recovery tests for the installer's actual journal functions."""
import importlib.util,json,sys,tempfile,unittest
import hashlib,sqlite3
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]/'platform/lighthouse/internal-stage/r537-installer'
sys.path.insert(0,str(ROOT))
import engine as e
spec=importlib.util.spec_from_file_location('r537_recovery',ROOT/'recovery.py')
recovery=importlib.util.module_from_spec(spec);spec.loader.exec_module(recovery)

class RecoveryTests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory(prefix='r537-recovery-test-');self.addCleanup(self.t.cleanup)
  self.root=Path(self.t.name);self.live=self.root/'src';self.live.mkdir();self.man=self.root/'manifest.json'
  self.file=self.live/'services/api/bsv1/app.py';self.file.parent.mkdir(parents=True);self.before=b'pre-release';self.after=b'candidate';self.file.write_bytes(self.after)
  self.man_before=b'{"code_digest":"base"}\n';self.man_after=b'{"code_digest":"target"}\n';self.man.write_bytes(self.man_after)
  self.backup=self.root/'backup';(self.backup/'files/services/api/bsv1').mkdir(parents=True)
  (self.backup/'files/services/api/bsv1/app.py').write_bytes(self.before);(self.backup/'manifest.before').write_bytes(self.man_before)
  e.MAN=self.man;e.trusted=lambda p,private=False:Path(p).read_bytes()
  e.atomic=lambda p,b,mode=0o644,uid=0,gid=0:Path(p).write_bytes(b)
  (self.backup/'journal.json').write_text(json.dumps({'files':{'services/api/bsv1/app.py':{'before':e.sha(self.before),'after':e.sha(self.after),'meta':(0o644,0,0)}},'manifest_before':e.sha(self.man_before),'manifest_after':e.sha(self.man_after),'manifest_meta':(0o644,0,0)}))
 def test_restore_after_simulated_partial_install(self):
  e.restore(self.live,self.backup)
  self.assertEqual(self.file.read_bytes(),self.before);self.assertEqual(self.man.read_bytes(),self.man_before)
 def test_refuse_unknown_post_failure_bytes(self):
  self.file.write_bytes(b'unrelated-later-change')
  with self.assertRaisesRegex(RuntimeError,'rollback drift'):
   e.restore(self.live,self.backup)
  self.assertEqual(self.file.read_bytes(),b'unrelated-later-change')
 def test_refuse_corrupt_backup(self):
  (self.backup/'files/services/api/bsv1/app.py').write_bytes(b'corrupt')
  with self.assertRaisesRegex(RuntimeError,'backup corrupt'):
   e.restore(self.live,self.backup)

class TransactionTests(unittest.TestCase):
 def run_transaction(self,fail_health=False):
  td=tempfile.TemporaryDirectory(prefix='r537-transaction-test-');self.addCleanup(td.cleanup)
  root=Path(td.name);live=root/'src';live.mkdir();manifest=root/'code-manifest.json';db=root/'pos.sqlite3'
  rel='services/api/bsv1/app.py';p=live/rel;p.parent.mkdir(parents=True);old=b'old-source';new=b'new-source';p.write_bytes(old)
  m={'code_digest':'base','files':{rel:e.sha(old)}};raw=(json.dumps(m)+'\n').encode();manifest.write_bytes(raw)
  with sqlite3.connect(db) as c:c.execute('create table preserved(v text)');c.execute("insert into preserved values('history')")
  oldvals={k:getattr(e,k) for k in ('MAN','DBPATH','UNITS','TIMER','SPEC','trusted','state','run','idle','manifest','dbcheck','gate','foundation','health','release_authorized')}
  self.addCleanup(lambda:[setattr(e,k,v) for k,v in oldvals.items()])
  e.MAN=manifest;e.DBPATH=db;e.UNITS=['unit-a','unit-b'];e.TIMER='timer-x'
  e.SPEC={'registered_drift':{},'changed_files':{rel:e.sha(new)},'request':{'base_digest':'base','target_digest':'target','changes_digest':'changes','scope':'scope','git_sha':'a'*40}}
  e.trusted=lambda path,private=False:Path(path).read_bytes()
  states={'timer-x':'active','unit-a':'active','unit-b':'active'}
  e.state=lambda unit:states.get(unit,'inactive')
  def run(*args,**kwargs):
   if args[0]=='systemctl' and args[1] in ('stop','start'):
    for unit in args[2:]:states[unit]='inactive' if args[1]=='stop' else 'active'
   return b''
  e.run=run;e.idle=lambda:None;e.manifest=lambda live:None;e.gate=lambda info:None;e.foundation=lambda:True;e.release_authorized=lambda m,changes:None
  info={'open_visits':0,'price_hash':'prices','release':'','map_match':True}
  e.dbcheck=lambda:info
  health_calls={'n':0}
  def health(*args):
   health_calls['n']+=1
   if fail_health and health_calls['n']==1:raise RuntimeError('simulated post-start health failure')
  e.health=health
  backup=root/'backup'
  try:result=e.transaction(live,{rel:new},{rel:e.sha(old)},raw,m,backup)
  except RuntimeError as ex:
   if not fail_health:raise
   self.assertIn('simulated post-start health failure',str(ex))
   self.assertEqual(p.read_bytes(),old);self.assertEqual(manifest.read_bytes(),raw)
   with sqlite3.connect(db) as c:self.assertEqual(c.execute('select v from preserved').fetchone()[0],'history')
   return 'rolled_back'
  self.assertEqual(p.read_bytes(),new)
  newmanifest=json.loads(manifest.read_text());self.assertEqual(newmanifest['code_digest'],result)
  self.assertFalse((backup/'pending.json').exists());self.assertTrue((backup/'orders-before.sqlite3').is_file())
  with sqlite3.connect(backup/'orders-before.sqlite3') as c:self.assertEqual(c.execute('select v from preserved').fetchone()[0],'history')
  return 'installed'
 def test_transaction_success_and_sqlite_backup(self):self.assertEqual(self.run_transaction(),'installed')
 def test_post_install_failure_restores_source_and_manifest(self):self.assertEqual(self.run_transaction(True),'rolled_back')

if __name__=='__main__':unittest.main()
