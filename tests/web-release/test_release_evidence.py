import json,unittest
from pathlib import Path
from verify_release_evidence import check
class Test(unittest.TestCase):
    def test_template_blocks(self):self.assertTrue(check(json.loads((Path(__file__).resolve().parents[2]/'contracts'/'web-release'/'acceptance.template.json').read_text())))
    def test_synthetic_structure_only(self):
        d=json.loads((Path(__file__).resolve().parents[2]/'contracts'/'web-release'/'acceptance.template.json').read_text());d.update(app='SYNTHETIC',release_commit='a'*40,staging_url='https://example.invalid/test/',production_approval=True,independent_review='synthetic',rollback_evidence='synthetic');d['automated']={k:{'status':'PASS','evidence':'synthetic'} for k in d['automated']}
        for x in d['devices']:x.update(status='PASS',device='synthetic',os='synthetic',browser_version='synthetic',date='synthetic',operator='synthetic',evidence='synthetic')
        self.assertEqual(check(d),[]);d['devices'][0]['status']='NOT_RUN';self.assertTrue(check(d))
if __name__=='__main__':unittest.main()
