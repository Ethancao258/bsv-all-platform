"""Staff knowledge transport; same identity session and existing catalog authority.
The C integration binds the actual private knowledge implementation to app.state.
No default fake backend, no fallback to POS sessions, no new database.
"""
from typing import Literal, Annotated
from decimal import Decimal, InvalidOperation
import os
from .hq_catalog_api import fail as catalog_fail
from copy import deepcopy
from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, StrictBool
from sqlalchemy import select
from domains.workforce.identity.models import Grant
from domains.workforce.identity.core import person_for_subject, has_action
from knowledge_core import KnowledgeError
from datetime import datetime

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
    approved: bool
    state: Literal["APPROVED","REFERENCE"] = "APPROVED"
    reference_price_cents: int | None = Field(default=None,ge=1,le=10000000)
    price_state: Literal["PUBLIC_REFERENCE","NO_PRICE","NOT_ON_MENU","INTERNAL","UNAVAILABLE"] = "UNAVAILABLE"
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
    role: Literal["ingredient","tool","garnish","consumable"] | None = None
    note: str = Field(default="",max_length=1000)
    location: Location | None = None
class StepMetadata(Safe):
    duration_sec: int | None = Field(default=None,ge=0,le=86400)
    image_ref: str | None = Field(default=None,max_length=128)
class Method(Safe):
    inputs: list[Input] = Field(default_factory=list,max_length=150)
    steps: list[str] = Field(default_factory=list,max_length=100)
    step_metadata: list[StepMetadata] = Field(default_factory=list,max_length=100)
    glassware: str = ""
    notes: str = ""
class Methods(Safe):
    standard: Method
    premix: Method | None = None
class ManagerInput(Safe):
    item_type: Literal["material","semifinished","asset","consumable"]
    item_id: str = Field(min_length=1,max_length=100)
    name: str = Field(default="",max_length=200)
    quantity: str = Field(default="",max_length=40)
    unit: str = Field(default="",max_length=40)
    role: Literal["ingredient","tool","garnish","consumable"] | None = None
    note: str = Field(default="",max_length=1000)
class ManagerMethod(Safe):
    inputs: list[ManagerInput] = Field(default_factory=list,max_length=150)
    steps: list[Annotated[str, Field(max_length=4000)]] = Field(default_factory=list,max_length=100)
    step_metadata: list[StepMetadata] = Field(default_factory=list,max_length=100)
    image_refs: list[str] = Field(default_factory=list,max_length=20)
    glassware: str = Field(default="",max_length=200)
    notes: str = Field(default="",max_length=4000)
class ManagerMethods(Safe):
    standard: ManagerMethod
    premix: ManagerMethod | None = None
class ManagerProduct(Safe):
    product_id: str = Field(pattern=r"^[CPK]\d{6}$")
    name: str
    recipe_revision_id: str = Field(min_length=1,max_length=120)
    methods: ManagerMethods
    alternative_enabled: StrictBool = False
    stores: list[Scope] = Field(default_factory=list,max_length=200)
    units: list[str] = Field(default_factory=list,max_length=200)
    source_warnings: list[str] = Field(default_factory=list,max_length=300)
    readiness_tokens: dict[str,str] = Field(default_factory=dict)
class LocationPath(Safe):
    path: list[Annotated[str,Field(min_length=1,max_length=120)]] = Field(min_length=1,max_length=8)
    note: str | None = Field(default=None,max_length=500)
    photo_ref: str | None = Field(default=None,max_length=128)
class ManagerLocation(Safe):
    revision_id: str = Field(min_length=1,max_length=120)
    area: str = Field(default="",max_length=120)
    station: str = Field(default="",max_length=120)
    cabinet: str = Field(default="",max_length=120)
    level: str = Field(default="",max_length=80)
    drawer: str = Field(default="",max_length=80)
    direction: str = Field(default="",max_length=80)
    note: str = Field(default="",max_length=500)
    existing_locations: list[LocationPath] = Field(default_factory=list,max_length=10)
    replacement_locations: list[LocationPath] | None = Field(default=None,max_length=10)
class PremixBatch(Safe):
    item_id: str = Field(pattern=r"^P\d{6}$")
    batch: str = Field(min_length=1,max_length=100)
    label: str = Field(min_length=1,max_length=200)
    expires_at: datetime
    storage_checked: StrictBool
class PremixConfirmation(Safe):
    expected_readiness: str = Field(min_length=1,max_length=256)
    enabled: StrictBool
    valid_until: datetime
    batches: list[PremixBatch] = Field(default_factory=list,max_length=100)
class ManagerDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["recipe","location","premix"]
    product_id: str = Field(pattern=r"^[CPK]\d{6}$")
    base_revision: str = Field(min_length=1,max_length=120)
    request_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    expected_actor: str | None = Field(default=None,max_length=80)
    reason: str = Field(min_length=8,max_length=500)
    alternative_enabled: StrictBool | None = None
    methods: ManagerMethods | None = None
    store_id: str | None = Field(default=None,max_length=100)
    item_type: Literal["material","semifinished","asset","consumable"] | None = None
    item_id: str | None = Field(default=None,max_length=100)
    location: ManagerLocation | None = None
    premix_confirmation: PremixConfirmation | None = None
class ManagerReceipt(Safe):
    draft_id: str = Field(min_length=1,max_length=120)
    replayed: StrictBool = False
    status: Literal["PENDING_REVIEW","REVIEWED_NOT_PUBLISHED","RELEASE_REQUESTED","ACTIVE","REJECTED","BLOCKED"]
class ManagerQueueItem(ManagerReceipt):
    kind: Literal["recipe","location","premix"]
    label: str
    summary: str
    reason: str
    created_by: str
    reviewed_by: str | None = None
    changes: list[str] = Field(default_factory=list,max_length=300)
class ManagerDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: str = Field(pattern=r"^[CPK]\d{6}$")
    decision: Literal["approve","reject","release"]
    reason: str = Field(min_length=8,max_length=500)
    request_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    expected_actor: str | None = Field(default=None,max_length=80)
    expected_status: Literal["PENDING_REVIEW","REVIEWED_NOT_PUBLISHED"]
    physical_evidence: str = Field(default="",max_length=1000)
class PremixEvidence(Safe):
    store_confirmed: StrictBool = False
    label_valid: StrictBool = False
    batch_valid: StrictBool = False
    expiry_valid: StrictBool = False
    method_approved: StrictBool = False
class SlotChoice(Item):
    product_id: str = Field(pattern=r"^[CM]\d{6}$")
class Slot(Safe):
    name: str
    quantity: str = ""
    selection_rule: str = ""
    fulfillment_constraint: str = ""
    choices: list[SlotChoice] = Field(default_factory=list,max_length=100)
class ReferenceProductLink(Safe):
    product_id: str = Field(pattern=r"^C\d{6}$")
    name: str = Field(min_length=1,max_length=200)
class Detail(Item):
    public_photo_reference: str = Field(default="",max_length=2000)
    reference_recipe_text: str = Field(default="",max_length=12000)
    reference_related_products: list[ReferenceProductLink] = Field(default_factory=list,max_length=100)
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    recipe_revision_id: str = Field(min_length=1,max_length=120)
    methods: Methods
    alternative_enabled: StrictBool = False
    premix_evidence: PremixEvidence = Field(default_factory=PremixEvidence)
    slots: list[Slot] = Field(default_factory=list,max_length=100)
    has_photo: bool = False
    allergens: str = ""

def validate_manager_location(location):
    """Blank physical paths cannot implicitly erase an approved location."""
    if location.replacement_locations is None and not any(getattr(location,k).strip() for k in ("area","station","cabinet","level","drawer","direction")):
        fail("LOCATION_EMPTY","至少填写一项实际存放位置，或明确选择清空。仅填写备注不会清空位置。",422)

def validate_manager_methods(body):
    """Reject blank steps, malformed quantities and duplicate input keys before any source write.
    Source adapter still owns actual reference, unit and revision validation.
    """
    for name,method in (("standard",body.methods.standard),("premix",body.methods.premix)):
        if method is None:continue
        label="标准做法" if name=="standard" else "替代做法"
        seen=set()
        for i,step in enumerate(method.steps,1):
            if not step.strip():fail("EMPTY_STEP",f"{label}第{i}步为空，请填写或移除。",422)
        for i,item in enumerate(method.inputs,1):
            key=(item.item_id,item.role or {"asset":"tool","consumable":"consumable"}.get(item.item_type,"ingredient"))
            if key in seen:fail("DUPLICATE_INPUT",f"{label}第{i}项物品重复，请核对合并数量。",422)
            seen.add(key)
            q=item.quantity.strip()
            # Match the canonical document validator; legacy free text must be reviewed, not guessed.
            if not q:fail("INVALID_AMOUNT",f"{label}第{i}项缺少实际用量，请核对后填写。",422)
            if q not in {"适量","按步骤"}:
                try:value=Decimal(q)
                except InvalidOperation:fail("INVALID_AMOUNT",f"{label}第{i}项请填写实际数字、适量或按步骤。",422)
                if not value.is_finite() or value<=0 or value>1000000 or value.as_tuple().exponent < -6:
                    fail("INVALID_AMOUNT",f"{label}第{i}项数量须大于零、不超过1000000，且最多六位小数。",422)
                if not item.unit.strip():fail("UNIT_REQUIRED",f"{label}第{i}项请填写实际单位。",422)

def sanitize_detail(raw, legal, store, product_id):
    # Never send arbitrary source fields (costs, suppliers, proof, internal IDs).
    if not isinstance(raw,dict) or (raw.get("approved") is not True and raw.get("state")!="REFERENCE"):
        fail("KNOWLEDGE_UNAPPROVED","此商品暂无已确认的制作指引。",404)
    raw=deepcopy(raw)
    if raw.get("state")=="REFERENCE":
        raw["approved"]=False
        raw["alternative_enabled"]=False
        raw["premix_evidence"]={}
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
                    item["location"]={k:loc[k] for k in ("area","station","cabinet","level","drawer","direction","note")}; item["location"].update(legal_entity_id=legal,store_id=store,item_type=item["item_type"],item_id=item["item_id"],confirmed=True)
    return result

def install_knowledge_ui(app,router,settings,current_session,grant_guard,web,hq):
    from fastapi.responses import JSONResponse
    @app.exception_handler(KnowledgeError)
    def knowledge_error(request,exc):
        status=403 if exc.code in {"FORBIDDEN","STORE_FORBIDDEN"} else 404 if exc.code in {"NOT_APPROVED","UNKNOWN_PRODUCT","PHOTO_MISSING"} else 503 if exc.code in {"SCOPE_UNCONFIRMED","SOURCE_UNAVAILABLE"} else 409 if exc.code.startswith("STALE") or exc.code in {"REVIEW_REQUIRED","IDEMPOTENCY_CONFLICT"} else 422
        return JSONResponse(status_code=status,content={"detail":{"code":exc.code,"message":str(exc)}},headers={"Cache-Control":"no-store"})
    def backend():
        value=getattr(app.state,"bsv_knowledge_backend",None)
        if value is None:
            fail("KNOWLEDGE_NOT_CONNECTED","制作知识资料尚未完成正式接入。")
        return value
    def authorized(request,legal,store):
        with router.session() as db:
            subject=grant_guard(request,db,ACTION,legal,store)
            person=person_for_subject(db,subject)
            if not person:fail("KNOWLEDGE_FORBIDDEN","员工身份未确认。",403)
            tr=person.tr_code
        service=backend()
        if not service.store_name(legal,store):
            fail("STORE_UNCONFIRMED","该门店的制作资料归属尚未确认。",403)
        return service,tr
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
        service,_=authorized(request,legal_entity_id,store_id)
        try:
            raw=service.search(legal_entity_id,store_id,q,kind,offset,50)
            if not isinstance(raw,dict) or not isinstance(raw.get("items"),list) or any(not isinstance(x,dict) or (x.get("state","APPROVED")=="APPROVED" and x.get("approved") is not True) or x.get("state","APPROVED") not in ("APPROVED","REFERENCE") for x in raw["items"]):
                fail("KNOWLEDGE_UNAPPROVED","列表包含未核准资料，暂不可显示。",409)
            data=SearchResult.model_validate(raw)
        except ValidationError:
            fail("KNOWLEDGE_UNAVAILABLE","已批准资料的格式尚未核验。")
        if len(data.items)>50 or any(kind!="ALL" and not x.product_id.startswith(kind) for x in data.items):
            fail("KNOWLEDGE_UNAVAILABLE","资料范围异常，请联系总部。")
        return data.model_dump()
    from . import guide_media
    @app.get("/api/v1/knowledge/detail",include_in_schema=False)
    def detail(request:Request,legal_entity_id:str,store_id:str,product_id:str):
        import re
        if not re.fullmatch(r"[CPK]\d{6}",product_id):fail("BAD_PRODUCT","请选择实际商品。",422)
        service,tr=authorized(request,legal_entity_id,store_id)
        result=sanitize_detail(service.detail(legal_entity_id,store_id,product_id,actor=tr),legal_entity_id,store_id,product_id)
        result["media"]=guide_media.links(legal_entity_id,store_id,product_id,result["recipe_revision_id"]) if result.get("approved") is True else {}
        return result
    @app.get("/api/v1/knowledge/photo",include_in_schema=False)
    def photo(request:Request,legal_entity_id:str,store_id:str,product_id:str,kind:Literal["product","recipe"]="product"):
        approved=detail(request,legal_entity_id,store_id,product_id)
        if kind in approved.get("media",{}):
            try:
                content,mime=guide_media.read(legal_entity_id,store_id,product_id,approved["recipe_revision_id"],kind)
            except (ValueError,OSError,PermissionError):
                fail("PHOTO_MISSING","图片文件未通过核验。",404)
            return Response(content,media_type=mime,headers={"Cache-Control":"no-store"})
        if kind=="recipe" or not approved["has_photo"]:fail("PHOTO_MISSING","暂无已确认图片。",404)
        service,_=authorized(request,legal_entity_id,store_id)
        content,mime=service.photo(legal_entity_id,store_id,product_id,approved["recipe_revision_id"])
        if mime not in {"image/jpeg","image/png","image/webp"} or not isinstance(content,bytes) or not 0<len(content)<=5*1024*1024:
            fail("PHOTO_MISSING","出品图暂不可读取。",404)
        return Response(content,media_type=mime,headers={"Cache-Control":"no-store"})

    # HQ management is a transport onto the same approved source, never another editor database.
    def manager_actor(request, action="hq.catalog.read"):
        from bsv_catalog_live import live_enabled
        if (settings.env!="isolated" and not live_enabled()) or os.getenv("BSV_HQ_CATALOG_ENABLE")!="1":
            catalog_fail("MODULE_DISABLED","商品中心尚未获准启用。",503)
        legal=os.getenv("BSV_HQ_CATALOG_LEGAL_ENTITY_ID","")
        if not legal:catalog_fail("SCOPE_REQUIRED","总部法人范围尚未配置。",503)
        with router.session() as db:
            subject=grant_guard(request,db,action,legal)
            grant_guard(request,db,"hq.catalog.confidential",legal)
            person=person_for_subject(db,subject)
            if not person:catalog_fail("AUTH_REQUIRED","需要统一人员身份。",403)
            tr=person.tr_code
        return legal,tr
    def manager_cap(request,legal,action):
        from domains.workforce.identity.core import DomainError
        with router.session() as db:
            try:grant_guard(request,db,action,legal)
            except DomainError as exc:
                if exc.status==403:return False
                raise
            return True
    def manager_service():
        service=backend()
        if not all(callable(getattr(service,k,None)) for k in ("manager_detail","manager_items","manager_location","manager_submit","manager_queue","manager_decide")):
            fail("KNOWLEDGE_MANAGER_NOT_CONNECTED","制作知识维护尚未接入正式审批。")
        return service
    def checked_product(service,legal,product_id):
        try:data=ManagerProduct.model_validate(service.manager_detail(legal,product_id))
        except ValidationError:fail("KNOWLEDGE_PRODUCT_UNCONFIRMED","暂无可编辑的实际商品资料。",404)
        if data.product_id!=product_id:fail("KNOWLEDGE_SCOPE","商品身份不一致。",409)
        data.stores=[s for s in data.stores if s.legal_entity_id==legal and service.store_name(legal,s.store_id)]
        return data
    @app.get("/hq-assets/knowledge-manager.js",include_in_schema=False)
    def manager_script():
        return FileResponse(hq/"knowledge-manager.js",media_type="text/javascript")
    @app.get("/api/v1/hq/knowledge/detail",include_in_schema=False)
    def manager_detail(request:Request,product_id:str):
        legal,tr=manager_actor(request)
        service=manager_service()
        data=checked_product(service,legal,product_id)
        return {"product":data.model_dump(),"actor":tr,"capabilities":{"draft":manager_cap(request,legal,"hq.catalog.draft"),"review":manager_cap(request,legal,"hq.catalog.review"),"release":manager_cap(request,legal,"hq.catalog.release.request")}}
    @app.get("/api/v1/hq/knowledge/items",include_in_schema=False)
    def manager_items(request:Request,q:str="",item_type:Literal["material","semifinished","asset","consumable"]="material"):
        legal,_=manager_actor(request)
        if len(q)>100:fail("BAD_QUERY","请缩短搜索词。",422)
        service=manager_service()
        try:items=[ManagerInput.model_validate(x) for x in service.manager_items(legal,q,item_type,50)]
        except ValidationError:fail("KNOWLEDGE_ITEM_UNAVAILABLE","物品登记格式尚未核验。")
        if len(items)>50 or any(x.item_type!=item_type or not x.name for x in items):fail("KNOWLEDGE_SCOPE","物品范围异常。",409)
        return {"items":[{"item_type":x.item_type,"item_id":x.item_id,"name":x.name,"unit":x.unit} for x in items]}
    @app.get("/api/v1/hq/knowledge/location",include_in_schema=False)
    def manager_location(request:Request,store_id:str,item_type:Literal["material","semifinished","asset","consumable"],item_id:str):
        legal,_=manager_actor(request)
        service=manager_service()
        if not service.store_name(legal,store_id):fail("STORE_UNCONFIRMED","请选择已确认归属的门店。",403)
        try:data=ManagerLocation.model_validate(service.manager_location(legal,store_id,item_type,item_id))
        except ValidationError:fail("LOCATION_UNAVAILABLE","位置资料尚未核验。")
        return data.model_dump()
    @app.post("/api/v1/hq/knowledge/drafts",include_in_schema=False)
    def manager_submit(request:Request,body:ManagerDraft):
        legal,tr=manager_actor(request,"hq.catalog.draft")
        if body.expected_actor is not None and body.expected_actor!=tr:fail("ACTOR_CHANGED","提交账号已切换，请恢复原账号。",403)
        service=manager_service()
        checked_product(service,legal,body.product_id)
        if len(body.reason.strip())<8:fail("REASON_REQUIRED","请填写至少8个字的实际修改理由。",422)
        if body.kind=="recipe":
            if body.methods is None or body.alternative_enabled is None or any(v is not None for v in (body.store_id,body.item_type,body.item_id,body.location,body.premix_confirmation)):
                fail("RECIPE_FIELDS","请选择完整制作标准及替代开关。",422)
            validate_manager_methods(body)
            if body.product_id.startswith(("C","P")) and not any(s.strip() for s in body.methods.standard.steps):fail("RECIPE_STEPS","请填写至少一个标准制作步骤。",422)
            if body.alternative_enabled and (not body.methods.premix or not any(s.strip() for s in body.methods.premix.steps)):
                fail("PREMIX_STEPS","开启替代做法前，请先填写实际制作步骤。",422)
        elif body.kind=="location":
            if not all((body.store_id,body.item_type,body.item_id,body.location)) or body.methods is not None or body.alternative_enabled is not None:
                fail("LOCATION_FIELDS","请选择门店和物品，填写位置。",422)
            if not service.store_name(legal,body.store_id):fail("STORE_UNCONFIRMED","该门店不在已确认范围。",403)
            if body.location.revision_id!=body.base_revision:fail("STALE_BASELINE","位置版本不一致。",409)
            if body.premix_confirmation is not None:fail("LOCATION_FIELDS","位置不能同时变更预调状态。",422)
            validate_manager_location(body.location)
        else:
            if not body.store_id or body.premix_confirmation is None or any(v is not None for v in (body.methods,body.alternative_enabled,body.item_type,body.item_id,body.location)):
                fail("PREMIX_FIELDS","请选择门店并填写实际预调核验。",422)
            if not service.store_name(legal,body.store_id):fail("STORE_UNCONFIRMED","门店不在已确认范围。",403)
        # The bound source implements real ID validation, optimistic revision, atomic
        # request idempotency, actor/scope ownership and independent approval.
        data=ManagerReceipt.model_validate(service.manager_submit(legal,tr,body.model_dump(mode="json",exclude={"expected_actor"})))
        if data.status!="PENDING_REVIEW" and not data.replayed:
            fail("RECEIPT_INVALID","新草稿必须先进入审核；请核对原审批结果。")
        return data.model_dump()
    @app.get("/api/v1/hq/knowledge/queue",include_in_schema=False)
    def manager_queue(request:Request,product_id:str):
        legal,tr=manager_actor(request)
        service=manager_service()
        if not any(manager_cap(request,legal,a) for a in ("hq.catalog.draft","hq.catalog.review","hq.catalog.release.request")):
            fail("KNOWLEDGE_FORBIDDEN","需要制作资料审批权限。",403)
        checked_product(service,legal,product_id)
        items=[ManagerQueueItem.model_validate(x).model_dump() for x in service.manager_queue(legal,product_id,100)]
        return {"items":items[:100]}
    @app.post("/api/v1/hq/knowledge/queue/{draft_id}/decision",include_in_schema=False)
    def manager_decide(request:Request,draft_id:str,body:ManagerDecision):
        legal,tr=manager_actor(request,"hq.catalog.release.request" if body.decision=="release" else "hq.catalog.review")
        if body.expected_actor is not None and body.expected_actor!=tr:fail("ACTOR_CHANGED","审批账号已切换，请恢复原账号。",403)
        service=manager_service()
        if not 1<=len(draft_id)<=120 or "/" in draft_id:fail("DRAFT_INVALID","请选择实际审批记录。",422)
        checked_product(service,legal,body.product_id)
        records=[ManagerQueueItem.model_validate(x) for x in service.manager_queue(legal,body.product_id,100)]
        row=next((x for x in records if x.draft_id==draft_id),None)
        if not row:fail("DRAFT_NOT_FOUND","未找到本商品的审批记录。",404)
        if row.created_by==tr:fail("SEPARATION_OF_DUTIES","不能审核本人提交的资料。",403)
        if body.decision=="release" and row.reviewed_by!=tr:fail("REVIEWER_REQUIRED","须由实际独立审核人申请生效。",403)
        if row.status!=body.expected_status:fail("STALE_REVIEW","审批进度已变化，请刷新记录。",409)
        if (body.decision=="release" and row.status!="REVIEWED_NOT_PUBLISHED") or (body.decision!="release" and row.status!="PENDING_REVIEW"):
            fail("STALE_REVIEW","当前审批状态不允许该操作，请刷新记录。",409)
        return ManagerReceipt.model_validate(service.manager_decide(legal,tr,draft_id,body.model_dump(mode="json",exclude={"expected_actor"}))).model_dump()
