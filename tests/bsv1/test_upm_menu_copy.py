import sys
import unittest
from pathlib import Path
from copy import deepcopy
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"services/api/bsv1"))
from bsv_upm_menu_copy import candidate,preview_item,digest,bundle_non_summary
A="a"*64
B="b"*64
D="d"*32
def fixture(domain="C"):
    rid=domain+"000001";kind="prepared" if domain=="C" else "bundle"
    old={"schema":"bsv.public-menu.v2","sale_release_id":"old-sale","stores":[{"store_id":"BSVM"}],"items":[{"product_id":rid,"kind":kind,"name":"原名","reference_price":{"amount":88},"active":True,"selectable":True,"flavor":"原介绍","story":"原故事","description":"商品简介：\n原介绍\n\n套餐内容：\n两杯","contents":"两杯"},{"product_id":"C000002","kind":"prepared","name":"不变"}]}
    new=deepcopy(old);new["items"][0].update(flavor="新介绍",story="新故事",description="商品简介：\n新介绍\n\n套餐内容：\n十杯",contents="十杯",reference_price={"amount":999},active=False,name="不应修改")
    draft={"id":D,"kind":"edit","domain":domain,"record_id":rid,"fields":{"产品故事" if domain=="C" else "完整商品文案":"新介绍"},"created_by":"TRA1","reviewed_by":"TRA2","status":"RELEASE_REQUESTED","baseline_sha256":B,"package":{"source_sha256":A}}
    receipt={"draft_id":D,"status":"RAW_REVISION_ACTIVE","baseline_sha256":B,"target_sha256":A}
    return old,new,draft,receipt
class TestUpmMenuCopy(unittest.TestCase):
    def test_copy_only(self):
        for domain in ("C","K"):
            with self.subTest(domain=domain):
                old,new,draft,receipt=fixture(domain)
                prior=digest(old)
                result=candidate(old,new,draft,receipt,A)
                self.assertEqual(result["items"][0]["flavor"],"原介绍" if domain=="C" else "新介绍")
                if domain=="C":self.assertEqual(result["items"][0]["story"],"新故事")
                self.assertEqual(result["items"][0]["reference_price"],{"amount":88})
                self.assertIs(result["items"][0]["active"],True)
                self.assertEqual(result["items"][0]["name"],"原名")
                self.assertEqual(result["items"][0]["contents"],"两杯")
                self.assertEqual(result["items"][1],old["items"][1])
                self.assertEqual(result["sale_release_id"],"old-sale")
                self.assertEqual(digest(old),prior)
                if domain=="K":self.assertEqual(result["items"][0]["description"],"商品简介：\n新介绍\n\n套餐内容：\n两杯")
    def test_reject_unapproved_or_mixed(self):
        for change in ({"reviewed_by":"TRA1"},{"fields":{"标注售价":"1"}},{"kind":"create"},{"status":"PENDING_REVIEW"}):
            with self.subTest(change=change):
                old,new,draft,receipt=fixture()
                with self.assertRaises(ValueError):candidate(old,new,{**draft,**change},receipt,A)
    def test_reject_stale_and_absent(self):
        old,new,draft,receipt=fixture()
        with self.assertRaises(ValueError):candidate(old,new,draft,receipt,B)
        old["items"].pop(0)
        with self.assertRaises(ValueError):candidate(old,new,draft,receipt,A)
    def test_reject_missing_summary_and_ambiguous_prior(self):
        old,new,draft,receipt=fixture("K")
        new["items"][0]["description"]="套餐内容：\n十杯"
        with self.assertRaises(ValueError):candidate(old,new,draft,receipt,A)
        old,new,draft,receipt=fixture("K")
        old["items"][0]["description"]="未知的历史格式"
        with self.assertRaises(ValueError):candidate(old,new,draft,receipt,A)
    def test_reject_filtered_story(self):
        old,new,draft,receipt=fixture()
        new["items"][0]["story"]=""
        with self.assertRaises(ValueError):candidate(old,new,draft,receipt,A)
    def test_bundle_preview_and_publish_only_summary(self):
        from bsv_layouts import registry
        from bsv_v9_import import SHEETS
        pages={page:[] for page in SHEETS}
        k=next(page for page in SHEETS if page.startswith("K_"))
        pages[k]=[{"id":"K000001","fields":{"套餐名称":"测试套餐","完整商品文案":"商品简介：\n原介绍\n套餐内容：\n两杯"}}]
        t=next(page for page in SHEETS if page.startswith("T_"))
        pages[t]=[{"id":f"T{i:06}","fields":{"门店ID":store["store_id"]}} for i,store in enumerate(registry(),1)]
        item=preview_item(pages,"K000001",{"完整商品文案":"商品简介：\n新介绍\n套餐内容：\n十杯\n购买须知：\n新条款"})
        self.assertEqual(item["description"],"商品简介：\n新介绍")
        self.assertEqual(item["flavor"],"新介绍")
        self.assertNotIn("十杯",str(item))
        self.assertNotIn("新条款",str(item))
        with self.assertRaises(ValueError):preview_item(pages,"K000001",{"完整商品文案":"套餐内容：\n十杯"})
    def test_raw_commercial_guard_preserves_all_non_summary_sections(self):
        original="商品标题\n原标题\n商品简介：\n原介绍\n套餐内容：\n两杯\n购买须知：\n原条款"
        revised=original.replace("原介绍","新介绍")
        self.assertEqual(bundle_non_summary(original),bundle_non_summary(revised))
        for change in (revised.replace("原标题","新标题"),revised.replace("两杯","十杯"),revised.replace("原条款","新条款")):
            self.assertNotEqual(bundle_non_summary(original),bundle_non_summary(change))
        for ambiguous in ("商品简介:\n新介绍\n套餐内容：\n两杯","商品简介：\n介绍\n套餐内容:\n两杯","商品简介：\n介绍\n商品介绍：\n另一介绍"):
            with self.assertRaises(ValueError):bundle_non_summary(ambiguous)
    def test_preview_reject_private(self):
        with self.assertRaises(ValueError):preview_item({},"C000001",{"配方文字":"secret"})
    def test_preview_actual_projection(self):
        from unittest.mock import patch
        from bsv_layouts import registry
        from bsv_v9_import import SHEETS
        pages={page:[] for page in SHEETS}
        pages["C_现场成品"]=[{"id":"C000001","fields":{"商品名称":"测试","产品故事":"原故事","配方文字":"PRIVATE_RECIPE","采购价":"PRIVATE_COST","标注售价":"88"}}]
        t=next(page for page in SHEETS if page.startswith("T_"))
        pages[t]=[{"id":f"T{i:06}","fields":{"门店ID":store["store_id"]}} for i,store in enumerate(registry(),1)]
        result=preview_item(pages,"C000001",{"产品故事":"明亮果香"})
        self.assertEqual(result["story"],"明亮果香")
        self.assertNotIn("PRIVATE",str(result))
        self.assertEqual(pages["C_现场成品"][0]["fields"]["产品故事"],"原故事")
if __name__=="__main__":unittest.main()
