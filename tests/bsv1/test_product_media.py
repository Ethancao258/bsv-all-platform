import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"services/api/bsv1"))
from bsv_product_media import stage,draft_bytes,eligible,filename,normalize

class ProductMediaTest(unittest.TestCase):
    def test_immutable_stage_and_exact_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            m=stage(root,b"synthetic bytes")
            self.assertEqual(stage(root,b"synthetic bytes"),m)
            d={"kind":"edit","domain":"C","record_id":"C000001","fields":{"成品图文件名":m["filename"]},"managed_photo":m}
            self.assertEqual(draft_bytes(root,d),b"synthetic bytes")
            with self.assertRaises(ValueError):draft_bytes(root,{**d,"fields":{"标注售价":"1"}})
            (root/m["filename"]).write_bytes(b"changed")
            with self.assertRaises(ValueError):draft_bytes(root,d)
    def test_scope_and_existing_review(self):
        rows={"C_现场成品":[{"id":"C000001","fields":{"二次图审核状态":"已核准"}}]}
        self.assertEqual(eligible(rows,"C000001")["id"],"C000001")
        for p in ["C000002","P000001","../C000001"]:
            with self.assertRaises(ValueError):eligible(rows,p)
        rows["C_现场成品"][0]["fields"]["二次图审核状态"]="待审核"
        with self.assertRaises(ValueError):eligible(rows,"C000001")
        with self.assertRaises(ValueError):filename("../bad")
    def test_decode_and_remove_metadata(self):
        try:from PIL import Image
        except ImportError:self.skipTest("Pillow optional dependency not installed")
        import io
        raw=io.BytesIO();Image.new("RGB",(100,100),"red").save(raw,format="JPEG",exif=b"Exif\x00\x00fixture")
        data=normalize(raw.getvalue())
        with Image.open(io.BytesIO(data)) as image:
            self.assertEqual(image.format,"JPEG")
            self.assertFalse(image.info.get("exif"))
        with self.assertRaises(ValueError):normalize(b"not an image")
if __name__=="__main__":unittest.main()
