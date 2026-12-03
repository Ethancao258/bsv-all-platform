"""Staff knowledge transport; same identity session and existing catalog authority.
The C integration binds the actual private knowledge implementation to app.state.
No default fake backend, no fallback to POS sessions, no new database.
"""
from typing import Literal
from copy import deepcopy
from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, StrictBool
from sqlalchemy import select
from domains.workforce.identity.models import Grant
from domains.workforce.identity.core import person_for_subject, has_action

ACTION = "store.knowledge.read"
def fail(code, message, status=503):
    raise HTTPException(status, detail={"code":code,"message":message})

class Safe(BaseModel):
    model_config = ConfigDict(extra="ignore")
class Scope(Safe):
    legal_entity_id: str
    store_id: str
    name: str
class Item(Safe):
    product_id: str = Field(pattern=r"^[CPK]\d{6}$")
    name: str = Field(min_length=1,max_length=200)
    english_name: str = Field(default="",max_length=200)
    category: str = Field(default="",max_length=100)
    approved: Literal[True]
class SearchResult(Safe):
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    total: int = Field(ge=0)
    items: list[Item] = Field(max_length=100)
class Location(Safe):
    legal_entity_id: str
    store_id: str
    item_type: str
    item_id: str
    confirmed: Literal[True]
    area: str = ""
    station: str = ""
    cabinet: str = ""
    level: str = ""
    drawer: str = ""
    direction: str = ""
    note: str = ""
class Input(Safe):
    item_type: Literal["material","semifinished","asset","consumable"]
    item_id: str = Field(min_length=1,max_length=100)
    name: str = Field(min_length=1,max_length=200)
    quantity: str = Field(default="",max_length=40)
    unit: str = Field(default="",max_length=40)
    location: Location | None = None
class Method(Safe):
    inputs: list[Input] = Field(default_factory=list,max_length=150)
    steps: list[str] = Field(default_factory=list,max_length=100)
    glassware: str = ""
    notes: str = ""
class Methods(Safe):
    standard: Method
    premix: Method | None = None
class PremixEvidence(Safe):
    store_confirmed: StrictBool = False
    label_valid: StrictBool = False
    batch_valid: StrictBool = False
    expiry_valid: StrictBool = False
    method_approved: StrictBool = False
class Slot(Safe):
    name: str
    quantity: str = ""
    choices: list[Item] = Field(default_factory=list,max_length=100)
class Detail(Item):
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    recipe_revision_id: str = Field(min_length=1,max_length=120)
    methods: Methods
    alternative_enabled: StrictBool = False
    premix_evidence: PremixEvidence = Field(default_factory=PremixEvidence)
    slots: list[Slot] = Field(default_factory=list,max_length=100)
    has_photo: bool = False
    allergens: str = ""

def sanitize_detail(raw, legal, store, product_id):
    # Never send arbitrary source fields (costs, suppliers, proof, internal IDs).
    if not isinstance(raw,dict) or raw.get("approved") is not True:
        fail("KNOWLEDGE_UNAPPROVED","此商品暂无已确认的制作指引。",404)
    raw=deepcopy(raw)
    evidence=raw.get("premix_evidence")
    usable=(raw.get("alternative_enabled") is True and isinstance(evidence,dict)
            and all(evidence.get(k) is True for k in ("store_confirmed","label_valid","batch_valid","expiry_valid","method_approved")))
    methods=raw.get("methods")
    if isinstance(methods,dict):
        if not usable:
            methods["premix"]=None
            raw["premix_evidence"]={}
        for method in methods.values():
            if not isinstance(method,dict):continue
            for item in method.get("inputs") or []:
                if not isinstance(item,dict):continue
                loc=item.get("location")
                if not isinstance(loc,dict) or loc.get("confirmed") is not True or (loc.get("legal_entity_id"),loc.get("store_id"),loc.get("item_type"),loc.get("item_id"))!=(legal,store,item.get("item_type"),item.get("item_id")):
                    item["location"]=None
    try:
        data=Detail.model_validate(raw)
    except ValidationError:
        fail("KNOWLEDGE_UNAPPROVED","此商品暂无完整、已确认的制作指引。",404)
    if data.product_id!=product_id:
        fail("KNOWLEDGE_SCOPE","资料身份不一致，暂不可查看。",409)
    usable=data.alternative_enabled and data.methods.premix is not None and all(data.premix_evidence.model_dump().values())
    if not usable:
        data.methods.premix=None
    for method in (data.methods.standard,data.methods.premix):
        if method is None: continue
        for item in method.inputs:
            loc=item.location
            if loc and (loc.legal_entity_id,loc.store_id,loc.item_type,loc.item_id)!=(legal,store,item.item_type,item.item_id):
                item.location=None
    result=data.model_dump(exclude={"premix_evidence"})
    result["premix_status"]="READY" if usable else "UNAVAILABLE" if data.alternative_enabled else "DISABLED"
    # Only the display fields are returned; no raw store identity from location rows.
    for method in result["methods"].values():
        if method:
            for item in method["inputs"]:
                loc=item.get("location")
                if loc:
                    item["location"]={k:loc[k] for k in ("area","station","cabinet","level","drawer","direction","note")}
    return result

def install_knowledge_ui(app,router,settings,current_session,grant_guard,web,hq):
    def backend():
        value=getattr(app.state,"bsv_knowledge_backend",None)
        if value is None:
            fail("KNOWLEDGE_NOT_CONNECTED","制作知识资料尚未完成正式接入。")
        return value
    def authorized(request,legal,store):
        with router.session() as db:
            grant_guard(request,db,ACTION,legal,store)
        service=backend()
        if not service.store_name(legal,store):
            fail("STORE_UNCONFIRMED","该门店的制作资料归属尚未确认。",403)
        return service
    @app.get("/staff/knowledge",include_in_schema=False)
    def page():
        return FileResponse(web/"knowledge.html")
    @app.get("/hq-assets/knowledge-ui.js",include_in_schema=False)
    def script():
        return FileResponse(hq/"knowledge-ui.js",media_type="text/javascript")
    @app.get("/hq-assets/knowledge-ui.css",include_in_schema=False)
    def style():
        return FileResponse(hq/"knowledge-ui.css",media_type="text/css")
    @app.get("/api/v1/knowledge/context",include_in_schema=False)
    def context(request:Request):
        with router.session() as db:
            sess=current_session(request,db)
            person=person_for_subject(db,sess.subject)
            if not person:fail("KNOWLEDGE_FORBIDDEN","当前账号未完成员工身份核验。",403)
            grants=db.scalars(select(Grant).where(Grant.tr_code==person.tr_code,Grant.action==ACTION,Grant.status=="active"))
            pairs=sorted({(g.legal_entity_id,g.store_id) for g in grants if g.store_id and has_action(db,sess.subject,ACTION,g.store_id,g.legal_entity_id)})
        if not pairs:fail("KNOWLEDGE_FORBIDDEN","当前账号没有门店制作资料权限。",403)
        service=backend()
        scopes=[]
        for legal,store in pairs:
            name=service.store_name(legal,store)
            if name:scopes.append(Scope(legal_entity_id=legal,store_id=store,name=name).model_dump())
        if not scopes:fail("STORE_UNCONFIRMED","已授权门店的资料归属尚未确认。",403)
        return {"stores":scopes}
    @app.get("/api/v1/knowledge/search",include_in_schema=False)
    def search(request:Request,legal_entity_id:str,store_id:str,q:str="",kind:Literal["ALL","C","P","K"]="ALL",offset:int=0):
        if len(q)>100 or not 0<=offset<=100000:fail("BAD_QUERY","请缩短搜索词或重新查询。",422)
        service=authorized(request,legal_entity_id,store_id)
        try:
            raw=service.search(legal_entity_id,store_id,q,kind,offset,50)
            if not isinstance(raw,dict) or not isinstance(raw.get("items"),list) or any(not isinstance(x,dict) or x.get("approved") is not True for x in raw["items"]):
                fail("KNOWLEDGE_UNAPPROVED","列表包含未核准资料，暂不可显示。",409)
            data=SearchResult.model_validate(raw)
        except ValidationError:
            fail("KNOWLEDGE_UNAVAILABLE","已批准资料的格式尚未核验。")
        if len(data.items)>50 or any(kind!="ALL" and not x.product_id.startswith(kind) for x in data.items):
            fail("KNOWLEDGE_UNAVAILABLE","资料范围异常，请联系总部。")
        return data.model_dump()
    @app.get("/api/v1/knowledge/detail",include_in_schema=False)
    def detail(request:Request,legal_entity_id:str,store_id:str,product_id:str):
        import re
        if not re.fullmatch(r"[CPK]\d{6}",product_id):fail("BAD_PRODUCT","请选择实际商品。",422)
        service=authorized(request,legal_entity_id,store_id)
        return sanitize_detail(service.detail(legal_entity_id,store_id,product_id),legal_entity_id,store_id,product_id)
    @app.get("/api/v1/knowledge/photo",include_in_schema=False)
    def photo(request:Request,legal_entity_id:str,store_id:str,product_id:str):
        approved=detail(request,legal_entity_id,store_id,product_id)
        if not approved["has_photo"]:fail("PHOTO_MISSING","暂无已确认出品图。",404)
        service=authorized(request,legal_entity_id,store_id)
        content,mime=service.photo(legal_entity_id,store_id,product_id,approved["recipe_revision_id"])
        if mime not in {"image/jpeg","image/png","image/webp"} or not isinstance(content,bytes) or not 0<len(content)<=5*1024*1024:
            fail("PHOTO_MISSING","出品图暂不可读取。",404)
        return Response(content,media_type=mime,headers={"Cache-Control":"no-store"})
