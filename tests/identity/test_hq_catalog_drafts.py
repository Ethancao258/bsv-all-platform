"""Synthetic-only candidate workflow checks, no real database/files."""
import hashlib
from pathlib import Path
from types import SimpleNamespace
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from services.api.identity import hq_catalog_api as m

SHA = "a"*64
OTHER = "b"*64
ROWS = {"C_现场成品":[{"id":"C000001","name":"演练","fields":{"商品名称":"演练","标注售价":88,"采购成本":20}}]}

def draft(**kwargs):
    body={"baseline_sha256":SHA,"kind":"edit","domain":"C","record_id":"C000001",
          "fields":{"商品名称":"新名称"},"reason":"这是一个完整演练理由"}
    body.update(kwargs)
    return m.Draft(**body)

def test_fields_and_immutable_id():
    m.check_draft(draft(),ROWS,SHA)
    assert "采购成本" not in m.visible_record(ROWS["C_现场成品"][0],"C")["fields"]
    for body in (draft(baseline_sha256=OTHER), draft(fields={"采购成本":"10"}),
                 draft(fields={"上架状态":"在售"}),draft(record_id="C999999"),
                 draft(domain="T"),draft(kind="create",record_id="C000002")):
        with pytest.raises(HTTPException):
            m.check_draft(body,ROWS,SHA)
    m.check_draft(draft(kind="create",record_id=""),ROWS,SHA)

def test_photo_and_duration_direct_api_cannot_bypass_operator_restrictions():
    from copy import deepcopy
    rows=deepcopy(ROWS)
    rows["C_现场成品"][0]["fields"].update({"成品图文件名":"old.png","制作时长（秒）":"30"})
    for fields,code in [({"成品图文件名":"unapproved.png"},"PHOTO_WORKFLOW_REQUIRED"),({"制作时长（秒）":"-1"},"INVALID_DURATION"),({"制作时长（秒）":"abc"},"INVALID_DURATION")]:
        with pytest.raises(HTTPException) as e:m.check_draft(draft(fields=fields),rows,SHA)
        assert e.value.detail["code"]==code

def test_copy_draft_rejects_mixed_and_filtered_content():
    from copy import deepcopy
    from bsv_layouts import registry
    from bsv_v9_import import SHEETS
    rows={page:[] for page in SHEETS}
    rows["C_现场成品"]=deepcopy(ROWS["C_现场成品"])
    rows["C_现场成品"][0]["fields"]["产品故事"]="原故事"
    t=next(page for page in SHEETS if page.startswith("T_"))
    rows[t]=[{"id":f"T{i:06}","fields":{"门店ID":store["store_id"]}} for i,store in enumerate(registry(),1)]
    m.check_draft(draft(fields={"产品故事":"新鲜果香"}),rows,SHA)
    for fields,code in [({"产品故事":"新鲜果香","标注售价":"99"},"MIXED_COPY_EDIT"),({"产品故事":"员工制作步骤"},"MENU_PREVIEW_INVALID")]:
        with pytest.raises(HTTPException) as e:m.check_draft(draft(fields=fields),rows,SHA)
        assert e.value.detail["code"]==code
    k=next(page for page in SHEETS if page.startswith("K_"))
    rows[k]=[{"id":"K000001","fields":{"套餐名称":"测试","完整商品文案":"商品简介：\n原简介\n套餐内容：\n两杯"}}]
    m.check_draft(draft(domain="K",record_id="K000001",fields={"完整商品文案":"商品简介：\n新简介\n套餐内容：\n两杯"}),rows,SHA)
    with pytest.raises(HTTPException) as e:
        m.check_draft(draft(domain="K",record_id="K000001",fields={"完整商品文案":"商品简介：\n新简介\n套餐内容：\n十杯"}),rows,SHA)
    assert e.value.detail["code"]=="COMMERCIAL_COPY_EDIT"

def test_dual_review_and_stale_baseline(tmp_path):
    one=m.new_draft(tmp_path,"ENTITY","TRA0001",draft().model_dump())
    review=m.Review(decision="approve",reason="已经独立检查全部草稿")
    for entity,actor,active,expected in [
        ("OTHER","TRA0002",SHA,404),("ENTITY","TRA0001",SHA,403),("ENTITY","TRA0002",OTHER,409)]:
        with pytest.raises(HTTPException) as e:
            m.review_draft(tmp_path,one["id"],entity,actor,review,active)
        assert e.value.status_code==expected
    out=m.review_draft(tmp_path,one["id"],"ENTITY","TRA0002",review,SHA)
    assert out["status"]=="REVIEWED_NOT_PUBLISHED"
    assert out["reviewed_by"]=="TRA0002"
    with pytest.raises(HTTPException):
        m.review_draft(tmp_path,one["id"],"ENTITY","TRA0002",review,SHA)

def test_module_disabled_and_authority_fail_closed(monkeypatch):
    app=FastAPI()
    m.install_catalog_routes(app,None,SimpleNamespace(env="production"),None,None,Path("."))
    client=TestClient(app)
    monkeypatch.setenv("BSV_HQ_CATALOG_ENABLE","1")
    assert client.get("/api/v1/hq/catalog/status").status_code==503
    assert client.post("/api/v1/hq/catalog/drafts",json=draft().model_dump()).status_code==503

def test_scanner_missing_rejected(monkeypatch):
    monkeypatch.delenv("BSV_HQ_CATALOG_SCANNER",raising=False)
    with pytest.raises(HTTPException) as e:
        m.scan(b"not a workbook")
    assert e.value.status_code==503

def test_private_directory_permissions(tmp_path,monkeypatch):
    tmp_path.chmod(0o755)
    monkeypatch.setenv("BSV_IMPORT_ROOT",str(tmp_path))
    with pytest.raises(HTTPException):
        m.private_root()
    tmp_path.chmod(0o700)
    assert m.private_root().is_dir()

def test_same_bytes_stale_baseline(tmp_path):
    from bsv_catalog_workbook_preview import preview_workbook
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"bsv1"))
    from make_fixture import write_fixture
    file=tmp_path/"base.xlsx"
    write_fixture(file)
    with pytest.raises(ValueError,match="数据库版本"):
        preview_workbook(file.read_bytes(),file,"0"*64)


def test_idempotent_draft_retry_keeps_original_and_rejects_changed_payload(tmp_path):
    body=draft(request_id="a"*32)
    calls=[]
    def build():
        calls.append(True)
        return body.model_dump()
    first=m.create_idempotent_draft(tmp_path,"ENTITY","TRA0001",body,build)
    second=m.create_idempotent_draft(tmp_path,"ENTITY","TRA0001",body,build)
    assert first["id"]==second["id"] and calls==[True]
    assert len(m.list_drafts(tmp_path,"ENTITY"))==1
    with pytest.raises(HTTPException) as exc:
        m.create_idempotent_draft(tmp_path,"ENTITY","TRA0001",draft(request_id="a"*32,fields={"商品名称":"不同"}),build)
    assert exc.value.detail["code"]=="REQUEST_CONFLICT"
    assert m.create_idempotent_draft(tmp_path,"ENTITY","TRA0002",body,build)["id"]!=first["id"]

def test_idempotent_draft_concurrent_requests(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    body=draft(request_id="b"*32)
    calls=[]
    def build():
        calls.append(True)
        return body.model_dump()
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda _:m.create_idempotent_draft(tmp_path,"ENTITY","TRA0001",body,build),range(8)))
    assert len({r["id"] for r in results})==1 and len(calls)==1


def test_request_receipt_cancel_and_late_post(tmp_path):
    body=draft(request_id="c"*32)
    build=lambda:body.model_dump()
    assert m.request_receipt(tmp_path,"ENTITY","TRA0001",body.request_id)=={"status":"NOT_FOUND"}
    assert m.request_receipt(tmp_path,"ENTITY","TRA0001",body.request_id,abandon=True)=={"status":"ABANDONED"}
    with pytest.raises(HTTPException) as exc:m.create_idempotent_draft(tmp_path,"ENTITY","TRA0001",body,build)
    assert exc.value.detail["code"]=="REQUEST_ABANDONED"
    assert not m.list_drafts(tmp_path,"ENTITY")
    row=m.create_idempotent_draft(tmp_path,"ENTITY","TRA0002",body,build)
    assert m.request_receipt(tmp_path,"ENTITY","TRA0002",body.request_id,abandon=True)=={"status":"RECORDED","draft_id":row["id"]}
    assert len(m.list_drafts(tmp_path,"ENTITY"))==1
    assert m.request_receipt(tmp_path,"OTHER","TRA0002",body.request_id)=={"status":"NOT_FOUND"}

def test_request_cancel_races_creation(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    body=draft(request_id="d"*32)
    def create():
        try:return m.create_idempotent_draft(tmp_path,"ENTITY","TRA0001",body,lambda:body.model_dump())["id"]
        except HTTPException as exc:
            assert exc.detail["code"]=="REQUEST_ABANDONED"
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        created=pool.submit(create)
        abandoned=pool.submit(m.request_receipt,tmp_path,"ENTITY","TRA0001",body.request_id,abandon=True)
        result=created.result();receipt=abandoned.result()
    assert (result is not None and receipt["status"]=="RECORDED" and len(m.list_drafts(tmp_path,"ENTITY"))==1) or (result is None and receipt["status"]=="ABANDONED" and not m.list_drafts(tmp_path,"ENTITY"))


def test_owner_approved_range_and_same_readiness(tmp_path,monkeypatch):
    import bsv_hq_ids as ids
    monkeypatch.delenv("BSV_HQ_CATALOG_ID_HISTORY_VERIFIED",raising=False)
    monkeypatch.setattr(ids,"range_policy",lambda:(900001,999999))
    assert ids.allocation_readiness(tmp_path)=="OWNER_APPROVED_NEW_RANGE"
    assert ids.allocate(tmp_path,"C","TRA0001",{"C000001"},history=set())==["C900002"]
    assert ids.allocate(tmp_path,"C","TRA0002",set(),history=set())==["C900003"]
    assert ids.allocate(tmp_path,"P","TRA0001",set(),history=set())==["P900002"]
    with pytest.raises(ValueError):
        ids.allocate(tmp_path,None,"TRA0001",set(),requested=["M000420"],history=set())
    with pytest.raises(ValueError):
        ids.allocate(tmp_path,"R","TRA0001",set(),history={"R999999"})
    (tmp_path/"verified-legacy-ids.json").write_text("{}")
    with pytest.raises(ValueError):ids.allocation_readiness(tmp_path)

def test_id_range_requires_explicit_policy():
    import bsv_hq_ids as ids
    policy={"status":"APPROVED_NEW_ID_RANGE","legal_entity":"BSV_ALL","start":900001,
            "end":999999,"domains":"CPMKRQ","approval_ref":"owner-authorized-range","legacy_history_complete":False}
    assert ids.parse_range_policy(policy)==(900001,999999)
    for edit in ({"approval_ref":""},{"legacy_history_complete":True},{"start":1},{"legal_entity":"OTHER"}):
        with pytest.raises(ValueError):ids.parse_range_policy({**policy,**edit})

def test_product_workspace_filters_only_exact_registered_draft_and_public_fields():
    rows=[
        {"id":"a","record_id":"C000001","kind":"edit","fields":{"产品故事":"new"},"status":"PENDING_REVIEW"},
        {"id":"b","record_id":"","kind":"sale","fields":{"C000001":"LIST"},"status":"SALE_ACTIVE"},
        {"id":"c","record_id":"C000001","kind":"knowledge_recipe","status":"KNOWLEDGE_ACTIVE"},
        {"id":"d","record_id":"C000002","kind":"edit","fields":{"标注售价":"90"},"status":"PENDING_REVIEW"},
    ]
    assert m.product_workflow_rows(rows,"C000001")==[
        {"id":"a","channel":"顾客文案","status":"PENDING_REVIEW"},
        {"id":"b","channel":"销售","status":"SALE_ACTIVE"},
        {"id":"c","channel":"制作知识","status":"KNOWLEDGE_ACTIVE"}]
    menu={"schema":"bsv.public-menu.v2","items":[{"product_id":"C000001","kind":"prepared","name":"fixture","story":"public","internal":"not exposed","reference_price":{"amount":88,"currency":"CNY","cost":1}}]}
    assert m.public_product_readback(menu,"C000001")["item"]=={"name":"fixture","story":"public","reference_price":{"amount":88,"currency":"CNY"}}
    assert m.public_product_readback(menu,"C000002")["item"] is None
    with pytest.raises(ValueError):m.public_product_readback({**menu,"items":menu["items"]*2},"C000001")

def test_unified_manager_target_fixed_ids_only():
    assert m.unified_manager_target({"id":"C000001"})=="/hq/catalog?product=C000001"
    assert m.unified_manager_target({"product_id":"P000002"})=="/hq/catalog?product=P000002"
    assert m.unified_manager_target({"new":"K"})=="/hq/catalog?new=K"
    assert m.unified_manager_target({"id":"C000001","product":"C000002"})=="/hq/catalog"
    assert m.unified_manager_target({"id":"https://example.invalid","next":"https://example.invalid"})=="/hq/catalog"
