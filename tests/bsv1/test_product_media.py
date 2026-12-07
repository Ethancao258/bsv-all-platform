import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"services/api/bsv1"))
from bsv_product_media import stage,draft_bytes,eligible,filename,normalize,replacement_eligible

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
    def test_unknown_existing_asset_id_blocks_replacement(self):
        from unittest.mock import patch
        rows={"C_现场成品":[{"id":"C000001","fields":{"二次图审核状态":"已核准","图片素材ID":"legacy-asset"}}]}
        with patch.dict("os.environ",{"BSV_PRODUCT_MEDIA_EXISTING_ASSET_ID_MODE":""}):
            self.assertEqual(eligible(rows,"C000001")["id"],"C000001")
            with self.assertRaises(ValueError):replacement_eligible(rows,"C000001")
        with patch.dict("os.environ",{"BSV_PRODUCT_MEDIA_EXISTING_ASSET_ID_MODE":"STABLE_LOGICAL_VERIFIED"}):
            self.assertEqual(replacement_eligible(rows,"C000001")["id"],"C000001")
    def test_decode_and_remove_metadata(self):
        try:from PIL import Image
        except ImportError:self.skipTest("Pillow optional dependency not installed")
        import io
        raw=io.BytesIO();exif=Image.Exif();exif[270]="private fixture";Image.new("RGB",(100,100),"red").save(raw,format="JPEG",exif=exif)
        data=normalize(raw.getvalue())
        with Image.open(io.BytesIO(data)) as image:
            self.assertEqual(image.format,"JPEG")
            self.assertFalse(image.info.get("exif"))
        with self.assertRaises(ValueError):normalize(b"not an image")

class PublicProductMediaTest(unittest.TestCase):
    def test_public_pointer_only(self):
        from bsv_product_media_public import candidate
        from copy import deepcopy
        m={"sha256":"a"*64,"size":50,"filename":filename("a"*64)}
        d={"id":"d"*32,"kind":"edit","domain":"C","record_id":"C000001","fields":{"成品图文件名":m["filename"]},"managed_photo":m,"status":"RELEASE_REQUESTED","created_by":"TR1","reviewed_by":"TR2","baseline_sha256":"b"*64,"package":{"source_sha256":"c"*64}}
        rec={"draft_id":d["id"],"status":"RAW_REVISION_ACTIVE","baseline_sha256":"b"*64,"target_sha256":"c"*64}
        old={"schema":"bsv.public-menu.v2","sale_release_id":"sale1","items":[{"product_id":"C000001","kind":"prepared","active":True,"photo":None,"reference_price":{"amount":88}},{"product_id":"K000001","kind":"bundle","photo":None}]}
        before=deepcopy(old)
        out,photo=candidate(old,d,rec,"c"*64)
        self.assertEqual(out["items"][0]["photo"],photo["pointer"])
        out["items"][0]["photo"]=None
        self.assertEqual(out,before);self.assertEqual(old,before)
        with self.assertRaises(ValueError):candidate(old,d,rec,"e"*64)
        with self.assertRaises(ValueError):candidate(old,{**d,"reviewed_by":"TR1"},rec,"c"*64)
    def test_sale_preserves_existing_managed_photo(self):
        from bsv_product_media_public import retain_approved_pointer,photo_pointer
        from bsv_product_media import sha
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);menu=root/"data"/"menu-public.json"
            data=b"fixture";pointer=photo_pointer("C000001",sha(data))
            path=root/pointer;path.parent.mkdir(parents=True);path.write_bytes(data)
            self.assertEqual(retain_approved_pointer(menu,{"photo":pointer},"C000001"),pointer)
            path.unlink()
            with self.assertRaises(ValueError):retain_approved_pointer(menu,{"photo":pointer},"C000001")

class ProductMediaBackupTest(unittest.TestCase):
    def test_manifest_restores_exact_bytes_and_detects_loss(self):
        from bsv_product_media_backup import manifest,verify
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);media=root/"media";drafts=root/"drafts";public=root/"public"
            for path in (media,drafts,public):path.mkdir()
            (media/"old.jpg").write_bytes(b"legacy")
            stage(drafts,b"draft")
            (public/"existing.jpg").write_bytes(b"published")
            expected=manifest(media,drafts,public)
            self.assertEqual(verify(expected,manifest(media,drafts,public))["files"],3)
            (public/"existing.jpg").unlink()
            with self.assertRaises(ValueError):verify(expected,manifest(media,drafts,public))
            (media/"link").symlink_to(drafts)
            with self.assertRaises(ValueError):manifest(media,drafts,public)
if __name__=="__main__":unittest.main()
