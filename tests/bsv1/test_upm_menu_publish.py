"""Synthetic local files only: no live HTTP, DB, grants or production writes."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"services/api/bsv1"))
import bsv_upm_menu_publish as p

class TestCopyReconciliation(unittest.TestCase):
    def test_private_evidence_is_immutable(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"evidence.json"
            p.write_private(path,{"status":"one"})
            with self.assertRaises(FileExistsError):p.write_private(path,{"status":"two"})
            self.assertEqual(json.loads(path.read_text()),{"status":"one"})
            self.assertEqual(path.stat().st_mode&0o777,0o600)
    def test_inspect_exact_readback_and_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);menu=root/"menu-public.json"
            prior={"items":[{"name":"old"}]};new={"items":[{"name":"new"}]}
            data={"previous_digest":p.digest(prior),"candidate_digest":p.digest(new),"active_sha":"a"*64}
            policy={"public_menu_json":str(menu),"public_menu_url":"fixture"}
            for origin,https,expected in [(prior,prior,"COPY_CANDIDATE_READY_NOT_PUBLISHED"),(new,new,"PUBLIC_COPY_ACTIVE"),(new,prior,"PUBLIC_COPY_ORIGIN_WRITTEN_HTTPS_PENDING"),({"items":[]},new,"PUBLIC_COPY_RECONCILIATION_REQUIRED")]:
                menu.write_text(json.dumps(origin))
                with patch.object(p,"checked_candidate",return_value=data),patch.object(p,"active_sha",return_value="a"*64),patch.object(p,"live_readback",return_value=https):
                    self.assertEqual(p.inspect(policy,"d"*32,root)["status"],expected)
            menu.write_text(json.dumps(prior))
            (root/("d"*32+".rollback-intent.json")).touch()
            with patch.object(p,"checked_candidate",return_value=data),patch.object(p,"active_sha",return_value="a"*64),patch.object(p,"live_readback",return_value=prior):
                self.assertEqual(p.inspect(policy,"d"*32,root)["status"],"PUBLIC_COPY_ROLLED_BACK")
            with self.assertRaisesRegex(ValueError,"rollback initiated"):
                p.apply(policy,"d"*32,root,root/"approval.json")

if __name__=="__main__":unittest.main()
