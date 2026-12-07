import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"services/api/bsv1"))
from bsv_upm_menu_copy import candidate,preview_item,digest
from copy import deepcopy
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
@pytest.mark.parametrize("domain",["C","K"])
def test_copy_only(domain):
    old,new,draft,receipt=fixture(domain)
    result=candidate(old,new,draft,receipt,A)
    assert result["items"][0]["flavor"]==("原介绍" if domain=="C" else "新介绍")
    if domain=="C":assert result["items"][0]["story"]=="新故事"
    assert result["items"][0]["reference_price"]=={"amount":88}
    assert result["items"][0]["active"] is True
    assert result["items"][0]["name"]=="原名"
    assert result["items"][0]["contents"]=="两杯"
    assert result["items"][1]==old["items"][1]
    assert result["sale_release_id"]=="old-sale"
    if domain=="K":assert result["items"][0]["description"]=="商品简介：\n新介绍\n\n套餐内容：\n两杯"
@pytest.mark.parametrize("change",[{"reviewed_by":"TRA1"},{"fields":{"标注售价":"1"}},{"kind":"create"},{"status":"PENDING_REVIEW"}])
def test_reject_unapproved_or_mixed(change):
    old,new,draft,receipt=fixture()
    with pytest.raises(ValueError):candidate(old,new,{**draft,**change},receipt,A)
def test_reject_stale_and_absent():
    old,new,draft,receipt=fixture()
    with pytest.raises(ValueError):candidate(old,new,draft,receipt,B)
    old["items"].pop(0)
    with pytest.raises(ValueError):candidate(old,new,draft,receipt,A)
def test_preview_reject_private():
    with pytest.raises(ValueError):preview_item({},"C000001",{"配方文字":"secret"})
