"""Offline fault/recovery tests for the installer's actual journal functions."""
import importlib.util,json,sys,tempfile,unittest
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

if __name__=='__main__':unittest.main()
