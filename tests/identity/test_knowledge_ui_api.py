"""Staff transport fail-closed and explicit response allowlist."""
from services.api.identity.api import app,router
from services.api.identity.knowledge_ui_api import sanitize_detail
from fastapi import HTTPException
from .conftest import create_person,onboard,grant_action
import pytest
def raw():
    return {"product_id":"C000001","name":"fixture","approved":True,"source_sha256":"a"*64,"recipe_revision_id":"r1","alternative_enabled":True,"methods":{"standard":{"inputs":[{"item_type":"material","item_id":"M000001","name":"fixture material","quantity":"30","unit":"mL","cost":99,"location":{"legal_entity_id":"DEMO_LEGAL","store_id":"BSVM","item_type":"material","item_id":"M000001","confirmed":True,"area":"other shop"}}],"steps":["fixture step"]},"premix":{"steps":["fixture premix"]}},"supplier":"secret","premix_evidence":{}}
def test_detail_hides_cross_store_cost_and_unconfirmed_premix():
    out=sanitize_detail(raw(),"DEMO_LEGAL","BSVT","C000001")
    assert out["methods"]["standard"]["inputs"][0]["location"] is None
    assert "cost" not in out["methods"]["standard"]["inputs"][0]
    assert "supplier" not in out and out["methods"]["premix"] is None
    assert out["premix_status"]=="UNAVAILABLE"
    value=raw();value["alternative_enabled"]=False
    assert sanitize_detail(value,"DEMO_LEGAL","BSVT","C000001")["premix_status"]=="DISABLED"
    value["approved"]=False
    with pytest.raises(HTTPException):sanitize_detail(value,"DEMO_LEGAL","BSVT","C000001")
def test_staff_transport_uses_real_session_and_scope(monkeypatch,client):
    class Adapter:
        def store_name(self,legal,store):return "fixture shop" if (legal,store)==("DEMO_LEGAL","BSVT") else None
        def search(self,legal,store,q,kind,offset,limit):return {"source_sha256":"a"*64,"total":1,"items":[{"product_id":"C000001","name":"fixture","approved":True,"cost":50}]}
        def detail(self,legal,store,product,*,actor):return raw()
    monkeypatch.setattr(app.state,"bsv_knowledge_backend",Adapter(),raising=False)
    assert client.get("/api/v1/knowledge/context").status_code==401
    user,one,two,tr,_=create_person("knowledge-http")
    onboard(tr,one,two)
    assert user.get("/api/v1/knowledge/context").status_code==403
    grant_action(tr,one,two,"store.knowledge.read",store="BSVT")
    assert user.get("/api/v1/knowledge/context").json()["stores"][0]["store_id"]=="BSVT"
    query={"legal_entity_id":"DEMO_LEGAL","store_id":"BSVT"}
    result=user.get("/api/v1/knowledge/search",params=query)
    assert result.status_code==200 and "cost" not in result.json()["items"][0]
    assert user.get("/api/v1/knowledge/search",params={**query,"store_id":"BSVM"}).status_code==403
    assert user.get("/api/v1/knowledge/detail",params={**query,"product_id":"C000001"}).status_code==200
    assert user.get("/staff/knowledge").status_code==200


@pytest.mark.parametrize("quantity,unit,steps,repeat,code",[
    ("-1","mL",["one"],False,"INVALID_AMOUNT"),
    ("NaN","mL",["one"],False,"INVALID_AMOUNT"),
    ("","mL",["one"],False,"INVALID_AMOUNT"),
    ("不清楚","mL",["one"],False,"INVALID_AMOUNT"),
    ("1000001","mL",["one"],False,"INVALID_AMOUNT"),
    ("0.0000001","mL",["one"],False,"INVALID_AMOUNT"),
    ("30","",["one"],False,"UNIT_REQUIRED"),
    ("30","mL",["one"," "],False,"EMPTY_STEP"),
    ("30","mL",["one"],True,"DUPLICATE_INPUT"),
])
def test_recipe_validation(quantity,unit,steps,repeat,code):
    from services.api.identity.knowledge_ui_api import ManagerDraft,validate_manager_methods
    item={"item_type":"material","item_id":"M000001","name":"fixture","quantity":quantity,"unit":unit}
    body=ManagerDraft(kind="recipe",product_id="C000001",base_revision="r1",request_id="a"*32,reason="fixture reason",alternative_enabled=False,methods={"standard":{"inputs":[item,item] if repeat else [item],"steps":steps}})
    with pytest.raises(HTTPException) as exc:validate_manager_methods(body)
    assert exc.value.detail["code"]==code


def test_location_note_cannot_implicitly_clear_physical_path():
    from services.api.identity.knowledge_ui_api import ManagerLocation,validate_manager_location
    with pytest.raises(HTTPException) as exc:
        validate_manager_location(ManagerLocation(revision_id="r1",note="只改备注"))
    assert exc.value.detail["code"]=="LOCATION_EMPTY"
    validate_manager_location(ManagerLocation(revision_id="r1",area="吧台",note="新备注"))
    validate_manager_location(ManagerLocation(revision_id="r1",replacement_locations=[]))
