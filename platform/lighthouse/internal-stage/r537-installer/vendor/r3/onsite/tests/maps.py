import json,shutil,unittest
from core import Core,a
from pathlib import Path
from unittest.mock import patch
class Maps(Core):
 def test_duplicate(self):
    target=Path(self.t.name)/'maps'
    shutil.copytree(a.bsv_layouts.MAP_DIR,target)
    with patch.object(a.bsv_layouts,'MAP_DIR',target):
        f=target/'BSVT.json'
        cfg=json.loads(f.read_text());cfg['seats'][0]['id']=cfg['seats'][1]['id']
        f.write_text(json.dumps(cfg))
        self.assertRaises(a.bsv_layouts.LayoutError,a.init_db)
        with a.db_read() as db:self.assertEqual(db.execute("select count(*) from seats where store_id='BSVT' and layout_enabled=1").fetchone()[0],17)
 def test_groups(self):
    self.actor.update(role='MANAGER')
    with a.db_read() as db:g=a.state(db,self.actor)['groups'][0]
    self.go('groups/set-mode',group_id=g['id'],mode='SPLIT')
    self.go('groups/set-mode',group_id=g['id'],mode='MERGED')
    self.go('seats/open',seat_id=g['primary_seat'])
    self.assertRaises(a.UserError,self.go,'groups/set-mode',group_id=g['id'],mode='SPLIT')
suite=unittest.TestSuite(Maps(k) for k in ('test_duplicate','test_groups'))
if not unittest.TextTestRunner().run(suite).wasSuccessful():exit(1)
