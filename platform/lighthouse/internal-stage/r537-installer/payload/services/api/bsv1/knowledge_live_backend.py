"""BSV knowledge V1 bridge to the registered PG catalog and existing HQ review queue.

No new catalog, identity or application process. Read transactions use the existing
catalog reader. The existing controlled release worker alone calls publish_knowledge.
A missing verified company/store/unit scope is a hard block, not a guessed default.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import fcntl
from uuid import UUID
from knowledge_core import Access, KnowledgeError, validate_document, validate_locations, fail
import pg_adapter as pg
from bsv_hq_ids import repository

APPROVED={"已批准","已核准","审核通过"}
ITEM_TYPES={"material":"M","semifinished":"P","asset":"M","consumable":"M"}
UI_TYPES={"M":"material","P":"semifinished","ASSET":"asset"}
# Explicit registered fields, never SELECT * from a material master.
PRODUCT_FIELDS={
 "C":("catalog.product","product_id",("name_zh","name_en","category_l1","recipe_text","prep_steps_full","glassware","prep_note_extra","allergen","recipe_version","content_review_status","final_image_file","image_review_second")),
 "P":("catalog.semifinished","semifinished_id",("name_zh","category_l1","recipe_text","prep_steps_full","package_qty","package_unit","shelf_life","storage_condition","sop_version","content_review_status")),
 "K":("catalog.bundle","bundle_id",("name_zh","category_l1","approval_status_raw","business_approval_status","bundle_contents","execution_condition")),
 "M":("catalog.material","material_id",("name_zh","category_l1","identity_role","spec_qty","spec_unit","review_status","operating_status","store_id")),
}
HASH_FIELDS={
 "C":("recipe_text","prep_steps_full","glassware","prep_note_extra","allergen","recipe_version","content_review_status"),
 "P":("recipe_text","prep_steps_full","package_qty","package_unit","shelf_life","storage_condition","sop_version","content_review_status"),
 "M":("identity_role","spec_qty","spec_unit","review_status","operating_status","store_id"),
 "K":("approval_status_raw","business_approval_status","bundle_contents","execution_condition"),
}
LOCATION_KEYS=("area","station","cabinet","level","drawer","direction","note")
ABSENT="ABSENT"

def digest(data):
    return hashlib.sha256(json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(",",":"),default=str).encode()).hexdigest()
def head_token(value):
    return str(value) if value else ABSENT
def parse_head(value):
    return None if value==ABSENT else pg.as_uuid(value)
def receipt(row,replayed=False):
    status={"KNOWLEDGE_ACTIVE":"ACTIVE","RELEASE_BLOCKED":"BLOCKED","RELEASE_RECONCILIATION_REQUIRED":"BLOCKED"}.get(row["status"],row["status"])
    return {"draft_id":row["id"],"status":status,"replayed":replayed}
def load_scope():
    raw=os.environ.get("BSV_KNOWLEDGE_SCOPE_FILE","")
    path=Path(raw)
    if not raw or not path.is_absolute() or path.resolve()!=path or not path.is_file():
        fail("SCOPE_UNCONFIRMED","制作资料法人、门店及单位范围尚未核验。")
    st=path.stat()
    if st.st_uid!=0 or st.st_mode&0o022:
        fail("SCOPE_UNCONFIRMED","制作资料范围文件权限不符合要求。")
    data=json.loads(path.read_text(encoding="utf-8"))
    if (data.get("status")!="APPROVED_KNOWLEDGE_SCOPE" or not data.get("approval_ref")
        or data.get("legal_entity_id")!=os.getenv("BSV_HQ_CATALOG_LEGAL_ENTITY_ID")
        or not data.get("legal_entity_id") or not isinstance(data.get("stores"),list)
        or not isinstance(data.get("units"),list) or not data["stores"] or not data["units"]
        or any(not isinstance(x,str) or not x.strip() or len(x)>100 for x in data["stores"]+data["units"])):
        fail("SCOPE_UNCONFIRMED","制作资料范围尚未批准。")
    return data

class Host:
    def __init__(self,scope,approval=None):
        self.scope=scope
        self.approval=approval
        self.store=None
    def require_entity(self,entity):
        if entity!=self.scope["legal_entity_id"]:fail("FORBIDDEN","法人范围不一致。")
    def active(self,cur):
        cur.execute("SELECT source_sha256 FROM catalog.active_content WHERE singleton_id=1")
        row=cur.fetchone()
        if not row:fail("SOURCE_UNAVAILABLE","目录没有活动版本。")
        return row[0].strip()
    def master(self,cur,entity,ref):
        self.require_entity(entity)
        if not isinstance(ref,str) or not re.fullmatch(r"[CPMK]\d{6}",ref):return None
        table,idcol,fields=PRODUCT_FIELDS[ref[0]]
        cur.execute("SELECT "+",".join(fields)+" FROM "+table+" WHERE "+idcol+"=%s AND _source_sha256=%s",(ref,self.active(cur)))
        row=cur.fetchone()
        return dict(zip(fields,row)) if row and row[0] else None
    def require_product(self,cur,entity,product):
        row=self.master(cur,entity,product)
        if not row or product[0] not in "CPK":fail("UNKNOWN_PRODUCT","商品不在实际活动目录。")
        return row
    def require_store(self,cur,entity,store):
        self.require_entity(entity)
        if store not in self.scope["stores"]:fail("STORE_FORBIDDEN","门店不在已批准法人范围。")
        cur.execute("SELECT store_name_zh FROM core.store WHERE store_id=%s AND _source_sha256=%s",(store,self.active(cur)))
        row=cur.fetchone()
        if not row or not row[0]:fail("STORE_FORBIDDEN","门店不在实际目录。")
        self.store=store
        return row[0]
    def resolve_item(self,cur,entity,typ,ref,draft=False):
        if typ not in ("M","P") or not isinstance(ref,str) or not ref.startswith(typ):return None
        row=self.master(cur,entity,ref)
        if not row:return None
        if typ=="M" and self.store and row.get("store_id") not in (None,"",self.store):return None
        if not draft and typ=="P" and row["content_review_status"] not in APPROVED:return None
        if (typ=="M" and row.get("operating_status") in {"停用","退役","报废","已报废"}) or (not draft and typ=="M" and row["review_status"] not in APPROVED):return None
        return {"name":row["name_zh"],"unit":row.get("package_unit") or row.get("spec_unit") or ""}
    def resolve_items(self,cur,entity,keys,draft=False):
        self.require_entity(entity)
        result={}
        sha=self.active(cur)
        for typ in ("M","P"):
            refs=sorted({i for t,i in keys if t==typ and isinstance(i,str) and i.startswith(typ)})
            if not refs:continue
            table,idcol,fields=PRODUCT_FIELDS[typ]
            cur.execute("SELECT "+idcol+","+",".join(fields)+" FROM "+table+" WHERE "+idcol+"=ANY(%s) AND _source_sha256=%s",(refs,sha))
            for row in cur.fetchall():
                v=dict(zip(fields,row[1:]))
                if not v["name_zh"]:continue
                if typ=="M" and self.store and v.get("store_id") not in (None,"",self.store):continue
                if not draft and typ=="P" and v["content_review_status"] not in APPROVED:continue
                if (typ=="M" and v.get("operating_status") in {"停用","退役","报废","已报废"}) or (not draft and typ=="M" and v["review_status"] not in APPROVED):continue
                result[(typ,row[0])]={"name":v["name_zh"],"unit":v.get("package_unit") or v.get("spec_unit") or ""}
        return result
    def units(self,cur,entity):
        self.require_entity(entity)
        return set(self.scope["units"])
    def recipe_rows(self,cur,product):
        col="output_product_id" if product.startswith("C") else "output_semifinished_id"
        cur.execute("SELECT recipe_step_id,input_material_id,input_qty,input_unit,recipe_text_step,prep_steps_full_step,prep_duration_sec,output_note_extra,review_status FROM catalog.recipe_step WHERE "+col+"=%s AND _source_sha256=%s ORDER BY _excel_row",(product,self.active(cur)))
        return cur.fetchall()
    def current_hashes(self,cur,entity,product,doc):
        data=self.require_product(cur,entity,product)
        deps={}
        for method in doc["methods"].values():
            for item in method["inputs"]:
                typ,ref=item["item_type"],item["item_id"]
                if not self.resolve_item(cur,entity,typ,ref):fail("UNKNOWN_ITEM","已关联物品失效。")
                master=self.master(cur,entity,ref)
                deps[ref]={k:master.get(k) for k in HASH_FIELDS[typ]}
        return self.active(cur),digest({"product":{k:data.get(k) for k in HASH_FIELDS[product[0]]},"recipe_rows":self.recipe_rows(cur,product),"items":deps})
    def require_media(self,cur,entity,doc):
        # Existing final-image route is authoritative. No invented asset mapping.
        # V1 opaque step/media refs need a registered media resolver; refuse new
        # or unknown refs rather than silently dropping them.
        for method in doc["methods"].values():
            if method.get("image_refs") or any(step.get("image_ref") for step in method["steps"]):
                fail("MEDIA_NOT_VERIFIED","该制作步骤媒体尚未接通已核准资源登记。")
    def require_approved_receipt(self,cur,approval_ref,entity,product,author,reviewer,revision,expected,source,dependency,doc):
        d=self.approval
        if not d or d["kind"]!="knowledge_recipe" or d["status"]!="RELEASE_REQUESTED":
            fail("APPROVAL_REQUIRED","没有真实受控审批。")
        if (approval_ref,entity,product,author,reviewer,revision,expected,source,dependency,doc)!=(d["id"],d["legal_entity"],d["record_id"],d["created_by"],d["reviewed_by"],str(UUID(d["id"])),parse_head(d["knowledge"]["base_revision"]),d["baseline_sha256"],d["dependency_sha256"],d["document"]):
            fail("APPROVAL_MISMATCH","制作内容与实际审批记录不一致。")
    def require_location_evidence(self,cur,entity,store,key,loc,evidence_ref,verifier):
        d=self.approval
        if (not d or d["kind"]!="knowledge_location" or evidence_ref!=d["id"] or verifier!=d.get("reviewed_by")
            or d["legal_entity"]!=entity or d["knowledge"]["store_id"]!=store
            or (d["item_type"],d["knowledge"]["item_id"])!=key or d["locations"]!=loc
            or not d.get("physical_evidence")):
            fail("LOCATION_EVIDENCE_REQUIRED","独立审核人须确认实际物品位置。")
    def require_premix_evidence(self,cur,entity,store,product,doc,enabled,valid_until,evidence_ref,verifier):
        d=self.approval
        if not d or d["kind"]!="knowledge_premix" or d["id"]!=evidence_ref or d["reviewed_by"]!=verifier:
            fail("PREMIX_EVIDENCE_REQUIRED","缺少本店实际核验记录。")
        evidence=d["knowledge"]["premix_confirmation"]
        if not enabled:return
        needed={x["item_id"] for x in doc["methods"]["premix"]["inputs"] if x["item_type"]=="P"}
        if {x["item_id"] for x in evidence["batches"]}!=needed or not d.get("physical_evidence"):
            fail("PREMIX_EVIDENCE_REQUIRED","实际预调批次未完整核验。")
        for row in evidence["batches"]:
            if (not row["batch"].strip() or not row["label"].strip() or not row["storage_checked"]
                or valid_until>datetime.fromisoformat(row["expires_at"])):
                fail("PREMIX_EVIDENCE_REQUIRED","批次瓶签、存储或有效期不符。")
    def audit(self,cur,event,entity,store,actor,revision):
        d=self.approval
        cur.execute("""INSERT INTO audit.knowledge_activation_event
        (draft_id,event_type,legal_entity_id,store_id,actor,revision_id,evidence)
        VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb) ON CONFLICT(draft_id,event_type) DO NOTHING""",
        (d["id"],event,entity,store,actor,revision,pg.jsonb({"created_by":d["created_by"],"reviewed_by":d["reviewed_by"],"review_reason":d["review_reason"],"physical_evidence":d.get("physical_evidence"),"request":d["knowledge"]})))

def ui_type(typ,role):
    return "semifinished" if typ=="P" else "asset" if typ=="ASSET" or role=="tool" else "consumable" if role=="consumable" else "material"
def ui_location(loc,entity,store,typ,ref):
    if not loc:return None
    return {"legal_entity_id":entity,"store_id":store,"item_type":typ,"item_id":ref,"confirmed":True,
            "area":"；".join(" · ".join(x["path"])+( "："+x["note"] if x.get("note") else "") for x in loc)}
def ui_method(method,resolve,entity=None,store=None):
    items=[]
    for x in method["inputs"]:
        role=x["role"];typ=ui_type(x["item_type"],role)
        name=x.get("name") or (resolve(x["item_type"],x["item_id"]) or {}).get("name") or x["item_id"]
        row={"item_type":typ,"item_id":x["item_id"],"name":name,"quantity":x["amount"],"unit":x.get("unit",""),"role":role,"note":x.get("note","")}
        if store is not None:row["location"]=ui_location(x.get("locations"),entity,store,typ,x["item_id"])
        items.append(row)
    return {"inputs":items,"steps":[x["text"] for x in method["steps"]],"step_metadata":[{k:v for k,v in x.items() if k!="text"} for x in method["steps"]],
            "glassware":method.get("glassware",""),"notes":method.get("notes",""),"image_refs":method.get("image_refs",[])}
def to_document(payload):
    result={"alternative_enabled":payload["alternative_enabled"],"methods":{}}
    for key,method in payload["methods"].items():
        if method is None:continue
        inputs=[]
        for x in method["inputs"]:
            typ=ITEM_TYPES[x["item_type"]]
            role=x.get("role") or {"asset":"tool","consumable":"consumable"}.get(x["item_type"],"ingredient")
            item={"item_type":typ,"item_id":x["item_id"],"role":role,"amount":x["quantity"],"unit":x["unit"]}
            if x.get("note"):item["note"]=x["note"]
            inputs.append(item)
        meta=method.get("step_metadata") or [{} for _ in method["steps"]]
        if len(meta)!=len(method["steps"]):fail("STEP_METADATA_MISMATCH","制作步骤附加信息不一致。")
        value={"inputs":inputs,"steps":[{"text":text,**{k:v for k,v in info.items() if v is not None}} for text,info in zip(method["steps"],meta)]}
        for field in ("glassware","notes","image_refs"):
            if method.get(field):value[field]=method[field]
        result["methods"][key]=value
    return result

class RequestBody:
    def __init__(self,request_id,payload):
        self.request_id=request_id;self.payload=payload
    def model_dump(self,**kwargs):
        return {'request_id':self.request_id,'payload':self.payload}

class KnowledgeBackend:
    def __init__(self,scope_loader=load_scope,repo_factory=repository):
        self.scope_loader=scope_loader
        self.repo_factory=repo_factory
    @contextmanager
    def read(self):
        host=Host(self.scope_loader())
        with self.repo_factory()._connection(confidential=True) as conn:
            with conn.transaction(),conn.cursor() as cur:
                cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                cur.execute("SELECT current_database()")
                if cur.fetchone()[0]!="bsv_all_prod":fail("SOURCE_UNAVAILABLE","不是登记的中央目录。")
                yield cur,host
    def store_name(self,legal,store):
        try:
            with self.read() as (cur,host):return host.require_store(cur,legal,store)
        except KnowledgeError as exc:
            if exc.code in {"STORE_FORBIDDEN","FORBIDDEN"}:return None
            raise
    def bundle_slots(self,cur,host,legal,product):
        master=host.require_product(cur,legal,product)
        if master["approval_status_raw"] not in APPROVED or master["business_approval_status"] not in APPROVED:
            fail("NOT_APPROVED","套餐尚未完成业务和资料审批。")
        cur.execute("SELECT slot_number,slot_name,quantity,selection_rule,candidate_product_id,fulfillment_constraint FROM catalog.bundle_slot WHERE slot_bundle_id=%s AND _source_sha256=%s ORDER BY slot_number,slot_row_id",(product,host.active(cur)))
        groups={}
        for number,name,quantity,rule,ref,constraint in cur.fetchall():
            if number is None or not name or quantity is None or quantity<=0 or not ref or ref[0] not in "CM":
                fail("REVIEW_REQUIRED","套餐槽位关联或数量不完整。")
            current=host.master(cur,legal,ref)
            if not current:fail("REVIEW_REQUIRED","套餐候选商品已失效。")
            if ref.startswith("M") and not host.resolve_item(cur,legal,"M",ref):fail("REVIEW_REQUIRED","套餐物品未核准。")
            if ref.startswith("C") and current["content_review_status"] not in APPROVED and not pg.recipe_head(cur,legal,ref):
                fail("REVIEW_REQUIRED","套餐候选成品未核准。")
            key=number
            value=groups.setdefault(key,{"name":name,"quantity":str(quantity),"selection_rule":rule or "","fulfillment_constraint":constraint or "","choices":[]})
            if (name,str(quantity),rule or "",constraint or "")!=(value["name"],value["quantity"],value["selection_rule"],value["fulfillment_constraint"]):
                fail("REVIEW_REQUIRED","同一套餐槽位的数量或规则冲突。")
            if any(x["product_id"]==ref for x in value["choices"]):fail("REVIEW_REQUIRED","套餐槽位候选重复。")
            value["choices"].append({"product_id":ref,"name":current["name_zh"],"approved":True})
        if not groups:fail("NOT_APPROVED","套餐尚未维护结构化槽位。")
        return list(groups.values())
    def search(self,legal,store,q,kind,offset,limit):
        from r5_pinyin import keys
        with self.read() as (cur,host):
            host.require_store(cur,legal,store);sha=host.active(cur)
            cur.execute("SELECT product_id FROM catalog.knowledge_recipe_head WHERE legal_entity_id=%s ORDER BY product_id",(legal,))
            ids=[row[0] for row in cur.fetchall()]
            if kind in ("ALL","K"):
                cur.execute("SELECT bundle_id FROM catalog.bundle WHERE _source_sha256=%s AND approval_status_raw=ANY(%s) AND business_approval_status=ANY(%s)",(sha,list(APPROVED),list(APPROVED)))
                ids=sorted(set(ids+[row[0] for row in cur.fetchall()]))
            items=[]
            for ref in ids:
                if kind!="ALL" and not ref.startswith(kind):continue
                master=host.master(cur,legal,ref)
                if not master:continue
                if ref.startswith("K"):
                    try:self.bundle_slots(cur,host,legal,ref)
                    except KnowledgeError:continue
                name=master["name_zh"];en=master.get("name_en") or "";cat=master.get("category_l1") or ""
                # Normalize real approved names; never fabricate aliases or bypass scope.
                import unicodedata
                def norm(v):
                    return "".join(c for c in unicodedata.normalize("NFKC",v).casefold() if c.isalnum())
                needle=norm(q); names=[norm(v) for v in (ref,name,en,*keys(name))]
                if needle and not any(needle in v for v in names+[norm(cat)]):continue
                rank=0 if not needle or needle in names else (1 if any(v.startswith(needle) for v in names) else 2 if any(needle in v for v in names) else 3)
                items.append((rank,{"product_id":ref,"name":name,"english_name":en,"category":cat,"approved":True}))
            items=[item for _,item in sorted(items,key=lambda pair:(pair[0],pair[1]["product_id"]))]
            # Explicit allowlist: show C/P/K historical references without inventing approval.
            known={x["product_id"] for x in items}
            import unicodedata as _ud
            def _norm(v):return "".join(c for c in _ud.normalize("NFKC",str(v or "")).casefold() if c.isalnum())
            _needle=_norm(q)
            for domain,table,idcol,enfield in (("C","catalog.product","product_id","name_en"),("P","catalog.semifinished","semifinished_id","NULL"),("K","catalog.bundle","bundle_id","NULL")):
                if kind not in ("ALL",domain):continue
                cur.execute("SELECT "+idcol+",name_zh,"+enfield+",category_l1 FROM "+table+" WHERE _source_sha256=%s ORDER BY "+idcol,(sha,))
                for ref,name,en,cat in cur.fetchall():
                    if not ref or not name or ref in known:continue
                    names=[_norm(v) for v in (ref,name,en,*keys(name))]
                    if _needle and not any(_needle in v for v in names+[_norm(cat)]):continue
                    items.append({"product_id":ref,"name":name,"english_name":en or "","category":cat or "","approved":False,"state":"REFERENCE"})
            prices=self.public_prices()
            for item in items:item.update(self.price_fields(item["product_id"],prices))
            return {"source_sha256":sha,"total":len(items),"items":items[offset:offset+limit]}
    @staticmethod
    def public_prices():
        from decimal import Decimal,InvalidOperation
        try:
            path=Path("/srv/bsv-catalog-public/cocktail/data/menu-public.json")
            if path.is_symlink() or path.stat().st_size>8*1024*1024:return None
            data=json.loads(path.read_bytes())
            if data.get("schema")!="bsv.public-menu.v2" or not isinstance(data.get("items"),list):return None
            prices={}
            for row in data["items"]:
                ref=row.get("product_id")
                if not isinstance(ref,str) or not re.fullmatch(r"[CK]\d{6}",ref) or ref in prices or row.get("kind")!=("prepared" if ref.startswith("C") else "bundle"):return None
                cents=None
                try:
                    p=row.get("reference_price") or {};v=p.get("amount")
                    if p.get("currency","CNY")=="CNY" and v is not None and not isinstance(v,bool):
                        d=Decimal(str(v))*100
                        if d.is_finite() and 0<d<=10000000 and d==d.to_integral_value():cents=int(d)
                except (InvalidOperation,ValueError,TypeError,AttributeError):pass
                prices[ref]=cents
            return prices
        except (OSError,ValueError,TypeError,AttributeError):return None
    @staticmethod
    def price_fields(product,prices):
        if product.startswith("P"):return {"reference_price_cents":None,"price_state":"INTERNAL"}
        if prices is None:return {"reference_price_cents":None,"price_state":"UNAVAILABLE"}
        if product not in prices:return {"reference_price_cents":None,"price_state":"NOT_ON_MENU"}
        cents=prices[product]
        return {"reference_price_cents":cents,"price_state":"PUBLIC_REFERENCE" if cents is not None else "NO_PRICE"}
    @staticmethod
    def published_photo_reference(product):
        from urllib.parse import quote,unquote
        if not re.fullmatch(r"C\d{6}",product):return ""
        try:
            path=Path("/srv/bsv-catalog-public/cocktail/data/menu-public.json")
            if path.is_symlink() or path.stat().st_size>8*1024*1024:return ""
            data=json.loads(path.read_bytes())
            if data.get("schema")!="bsv.public-menu.v2":return ""
            rows=[x for x in data["items"] if x.get("product_id")==product and x.get("kind")=="prepared"]
            if len(rows)!=1:return ""
            raw=rows[0].get("photo")
            if not isinstance(raw,str) or len(raw)>600:return ""
            raw=unquote(raw).removeprefix("./")
            if not raw.startswith(("assets/","images/")) or not re.fullmatch(r"[\w\u3400-\u9fff./ ()-]+",raw):return ""
            if any(x in ("",".","..") for x in raw.split("/")) or Path(raw).suffix.lower() not in {".jpg",".jpeg",".png",".webp"}:return ""
            if raw.startswith("assets/upm-products/") and not raw.startswith("assets/upm-products/"+product+"/"):return ""
            return "https://bsvm.cn/cocktail/"+quote(raw,safe="/")
        except (OSError,ValueError,TypeError,AttributeError,KeyError):return ""
    def reference_master(self,cur,host,legal,product):
        # P reference read is deliberately limited to existing granted display fields.
        if not product.startswith("P"):return host.require_product(cur,legal,product)
        host.require_entity(legal)
        fields=("name_zh","category_l1","recipe_text","prep_steps_full","package_qty","package_unit","shelf_life","storage_condition","sop_version")
        cur.execute("SELECT "+",".join(fields)+" FROM catalog.semifinished WHERE semifinished_id=%s AND _source_sha256=%s",(product,host.active(cur)))
        row=cur.fetchone()
        if not row or not row[0]:fail("UNKNOWN_PRODUCT","商品不在实际活动目录。")
        return dict(zip(fields,row))
    def detail(self,legal,store,product,*,actor):
        with self.read() as (cur,host):
            host.require_store(cur,legal,store)
            if product.startswith("P") and not pg.recipe_head(cur,legal,product):
                return self.reference_detail(cur,host,legal,store,product,self.reference_master(cur,host,legal,product))
            master=host.require_product(cur,legal,product)
            if product.startswith("K"):
                try:slots=self.bundle_slots(cur,host,legal,product)
                except KnowledgeError as exc:
                    if exc.code not in {"NOT_APPROVED","REVIEW_REQUIRED"}:raise
                    return self.reference_detail(cur,host,legal,store,product,master)
                return {"product_id":product,"name":master["name_zh"],"category":master.get("category_l1") or "",
                    "approved":True,"source_sha256":host.active(cur),"recipe_revision_id":"K-"+digest(slots),
                    "methods":{"standard":{"inputs":[],"steps":[],"notes":master.get("execution_condition") or ""},"premix":None},
                    "alternative_enabled":False,"slots":slots,"has_photo":False,**self.price_fields(product,self.public_prices())}
            access=Access(actor,legal,frozenset({store}),frozenset({"knowledge.read"}))
            try:
                value=pg.read_staff(cur,access=access,entity=legal,store=store,product=product,host=host)
            except KnowledgeError as exc:
                if exc.code!="NOT_APPROVED":raise
                return self.reference_detail(cur,host,legal,store,product,master)
            methods={};allowed=False
            for method in value["methods"]:
                if method["id"]=="premix":allowed=True
                if method["available"]:methods[method["id"]]=ui_method(method,lambda t,i:None,legal,store)
            available="premix" in methods
            # These flags are derived from original core's actual stored, approved,
            # exact-revision readiness and expiry checks, not the global toggle.
            evidence={key:available for key in ("store_confirmed","label_valid","batch_valid","expiry_valid","method_approved")}
            return {"product_id":product,"name":master["name_zh"],"english_name":master.get("name_en") or "","category":master.get("category_l1") or "",
                    "approved":True,"source_sha256":value["source_sha256"],"recipe_revision_id":value["recipe_revision_id"],
                    "methods":{"standard":methods["standard"],"premix":methods.get("premix")},"alternative_enabled":allowed,"premix_evidence":evidence,
                    "has_photo":bool(self._approved_photo(master,product)),"allergens":master.get("allergen") or "","public_photo_reference":self.published_photo_reference(product),**self.price_fields(product,self.public_prices())}
    def reference_detail(self,cur,host,legal,store,product,master):
        # Historical content only. Never assert physical readiness, approval or location.
        steps=[];notes=[];inputs=[];related={}
        def txt(value):return str(value).strip() if value is not None else ""
        if product.startswith("K"):
            for label,key in (("原套餐内容","bundle_contents"),("原交付条件","execution_condition")):
                if txt(master.get(key)):notes.append(label+"："+txt(master[key]))
            # The original slot definitions are display references, not checkout rules.
            cur.execute("SELECT slot_name,quantity,selection_rule,candidate_product_id,fulfillment_constraint FROM catalog.bundle_slot WHERE slot_bundle_id=%s AND _source_sha256=%s ORDER BY slot_number,slot_row_id",(product,host.active(cur)))
            for name,qty,rule,ref,constraint in cur.fetchall():
                # Do not display another store's material identity. Preserve slot text, not an unverified cross-store link.
                ref_text=""
                if isinstance(ref,str) and re.fullmatch(r"C\d{6}",ref):
                    candidate=host.master(cur,legal,ref)
                    if candidate:
                        ref_text=txt(candidate.get("name_zh"))+"（"+ref+"）"
                        if txt(candidate.get("name_zh")):related[ref]={"product_id":ref,"name":txt(candidate["name_zh"])[:200]}
                elif isinstance(ref,str) and re.fullmatch(r"M\d{6}",ref):
                    candidate=host.master(cur,legal,ref)
                    if candidate and candidate.get("store_id") in (None,"",store):ref_text=txt(candidate.get("name_zh"))
                line=" · ".join(x for x in (txt(name),"数量 "+txt(qty) if qty is not None else "数量待确认",ref_text,txt(rule),txt(constraint)) if x)
                if line:steps.append(line)
        else:
            full=txt(master.get("prep_steps_full"));recipe=txt(master.get("recipe_text"))
            if full:steps.append(full)
            elif recipe:steps.append(recipe)
            if full and recipe and recipe not in full:notes.append("原配方摘要："+recipe)
            if txt(master.get("prep_note_extra")):notes.append(txt(master["prep_note_extra"]))
            if product.startswith("P"):
                for label,value in (("包装规格"," ".join(x for x in (txt(master.get("package_qty")),txt(master.get("package_unit"))) if x)),("保质期",txt(master.get("shelf_life"))),("储存条件",txt(master.get("storage_condition")))):
                    if value:notes.append(label+"："+value)
            for _,ref,qty,unit,rawstep,prepstep,_,_,_ in host.recipe_rows(cur,product):
                if not isinstance(ref,str) or not re.fullmatch(r"[MP]\d{6}",ref):continue
                if ref.startswith("P"):
                    cur.execute("SELECT name_zh FROM catalog.semifinished WHERE semifinished_id=%s AND _source_sha256=%s",(ref,host.active(cur)))
                    row=cur.fetchone();name=row[0] if row else None
                else:
                    row=host.master(cur,legal,ref)
                    if not row or row.get("store_id") not in (None,"",store):continue
                    name=row.get("name_zh")
                if not name:continue
                inputs.append({"item_type":"semifinished" if ref.startswith("P") else "material","item_id":ref,"name":str(name)[:200],"quantity":txt(qty)[:40],"unit":txt(unit)[:40],"note":"原配方登记，未核准；实际用量与位置须核对。","location":None})
        result={"product_id":product,"name":master["name_zh"],"english_name":master.get("name_en") or "","category":master.get("category_l1") or "","approved":False,"state":"REFERENCE","source_sha256":host.active(cur),"recipe_revision_id":"REFERENCE-"+str(product),"methods":{"standard":{"inputs":inputs[:150],"steps":steps[:100],"glassware":master.get("glassware") or "","notes":"\n".join(notes)},"premix":None},"alternative_enabled":False,"premix_evidence":{},"slots":[],"has_photo":bool(self._approved_photo(master,product)),"allergens":master.get("allergen") or ""}
        result["reference_related_products"]=list(related.values())[:100]
        result["public_photo_reference"]=self.published_photo_reference(product)
        result["reference_recipe_text"]=txt(master.get("recipe_text"))[:12000] if not product.startswith("K") else ""
        result.update(self.price_fields(product,self.public_prices()))
        return result
    @staticmethod
    def _approved_photo(master,product):
        if not product.startswith("C") or master.get("image_review_second") not in APPROVED:return None
        from bsv_collab import _media_file
        import mimetypes
        file=_media_file(product,master.get("final_image_file"))
        try:
            if file and 0<file.stat().st_size<=5*1024*1024 and mimetypes.guess_type(str(file))[0] in {"image/jpeg","image/png","image/webp"}:return file
        except OSError:pass
        return None
    def photo(self,legal,store,product,revision):
        import mimetypes
        with self.read() as (cur,host):
            host.require_store(cur,legal,store)
            head=pg.recipe_head(cur,legal,product)
            if revision=="REFERENCE-"+product:
                if head:fail("STALE_HEAD","制作版本已更新，请重新读取。")
            elif str(head)!=revision:fail("STALE_HEAD","制作版本已更新，请重新读取。")
            file=self._approved_photo(host.require_product(cur,legal,product),product)
            if not file or file.stat().st_size>5*1024*1024:fail("PHOTO_MISSING","没有经核准的出品图。")
            return file.read_bytes(),mimetypes.guess_type(str(file))[0]
    def readiness_token(self,cur,legal,store,product,revision):
        cur.execute("SELECT evidence_ref FROM catalog.knowledge_premix_readiness WHERE legal_entity_id=%s AND store_id=%s AND product_id=%s AND revision_id=%s",(legal,store,product,revision))
        row=cur.fetchone()
        return row[0] if row else ABSENT
    def manager_detail(self,legal,product):
        with self.read() as (cur,host):
            master=self.reference_master(cur,host,legal,product) if product.startswith("P") else host.require_product(cur,legal,product)
            if product.startswith("K"):fail("BUNDLE_USE_CATALOG","套餐组成继续使用既有套餐主档。")
            cur.execute("""SELECT r.revision_id,r.document FROM catalog.knowledge_recipe_head h JOIN catalog.knowledge_recipe_revision r
            USING(legal_entity_id,product_id,revision_id) WHERE h.legal_entity_id=%s AND h.product_id=%s""",(legal,product))
            row=cur.fetchone()
            warnings=[]
            if row:version,doc=str(row[0]),row[1]
            else:
                version=ABSENT;inputs=[];steps=[]
                for _,ref,qty,unit,_,text,_,_,_ in host.recipe_rows(cur,product):
                    if ref and qty and unit:
                        if any(x["item_id"]==ref for x in inputs):
                            warnings.append(f"原配方多次使用 {ref}，请核对每次用量及步骤后整理；未自动合并。")
                        inputs.append({"item_type":"M","item_id":ref,"role":"ingredient","amount":str(qty),"unit":unit})
                    elif ref: warnings.append(f"原配方 {ref} 缺数量或单位，须按原始资料补齐。")
                    if text and str(text).strip():steps.append({"text":str(text)})
                if master.get("prep_steps_full"):steps=[{"text":master["prep_steps_full"]}]
                elif not steps and master.get("recipe_text"):steps=[{"text":master["recipe_text"]}]
                if master.get("recipe_text") and not inputs:warnings.append("原配方文字存在但尚无已关联物料用量；请按实际制作逐项关联，不得猜测编号。")
                doc={"alternative_enabled":False,"methods":{"standard":{"inputs":inputs,"steps":steps,"glassware":master.get("glassware") or "","notes":master.get("prep_note_extra") or ""}}}
            stores=[]
            for store in host.scope["stores"]:
                try:name=host.require_store(cur,legal,store)
                except KnowledgeError:continue
                stores.append({"legal_entity_id":legal,"store_id":store,"name":name})
            methods={k:ui_method(v,lambda t,i:host.resolve_item(cur,legal,t,i,draft=True)) for k,v in doc["methods"].items()}
            return {"product_id":product,"name":master["name_zh"],"recipe_revision_id":version,"methods":{"standard":methods["standard"],"premix":methods.get("premix")},"alternative_enabled":doc["alternative_enabled"],"stores":stores,"units":sorted(host.units(cur,legal)),"source_warnings":warnings,"readiness_tokens":{s["store_id"]:self.readiness_token(cur,legal,s["store_id"],product,version) if version!=ABSENT else ABSENT for s in stores}}
    def manager_items(self,legal,q,item_type,limit):
        typ=ITEM_TYPES[item_type]
        with self.read() as (cur,host):
            host.require_entity(legal);table,idcol,fields=PRODUCT_FIELDS[typ]
            cur.execute("SELECT "+idcol+",name_zh FROM "+table+" WHERE _source_sha256=%s AND (name_zh ILIKE %s OR "+idcol+"=%s) ORDER BY name_zh,"+idcol+" LIMIT 300",(host.active(cur),"%"+q+"%",q))
            rows=cur.fetchall()
            items=host.resolve_items(cur,legal,{(typ,x[0]) for x in rows},draft=True)
            return [{"item_type":item_type,"item_id":ref,"name":name,"unit":items[(typ,ref)]["unit"]} for ref,name in rows if (typ,ref) in items][:limit]
    def manager_location(self,legal,store,item_type,item_id):
        with self.read() as (cur,host):
            host.require_store(cur,legal,store);typ=ITEM_TYPES[item_type]
            if not host.resolve_item(cur,legal,typ,item_id):fail("UNKNOWN_ITEM","物品未登记或尚未核准。")
            cur.execute("""SELECT r.location_revision_id,r.locations FROM catalog.knowledge_location_head h
            JOIN catalog.knowledge_location_revision r USING(legal_entity_id,store_id,item_type,item_id,location_revision_id)
            WHERE h.legal_entity_id=%s AND h.store_id=%s AND h.item_type=%s AND h.item_id=%s""",(legal,store,typ,item_id))
            row=cur.fetchone();loc=row[1] if row else []
            result={k:"" for k in LOCATION_KEYS}
            if loc:result.update(area=loc[0]["path"][0],note=loc[0].get("note",""))
            if loc:
                for key,part in zip(LOCATION_KEYS[1:-1],loc[0]["path"][1:]):result[key]=part
            return {"revision_id":head_token(row[0] if row else None),**result,"existing_locations":loc}
    def manager_submit(self,legal,actor,payload):
        from services.api.identity.hq_catalog_api import private_root,create_idempotent_draft
        root=private_root()
        def build():
            with self.read() as (cur,host):
                product=payload["product_id"];host.require_product(cur,legal,product)
                kind=payload["kind"];record={"kind":"knowledge_"+kind,"domain":product[0],"record_id":product,"reason":payload["reason"],"baseline_sha256":host.active(cur),"knowledge":payload}
                if kind=="recipe":
                    if head_token(pg.recipe_head(cur,legal,product))!=payload["base_revision"]:fail("STALE_BASELINE","制作版本已更新。")
                    doc=validate_document(to_document(payload),lambda t,i:host.resolve_item(cur,legal,t,i,draft=True),host.units(cur,legal))
                    host.require_media(cur,legal,doc);_,dep=host.current_hashes(cur,legal,product,doc)
                    record.update(document=doc,dependency_sha256=dep)
                elif kind=="location":
                    host.require_store(cur,legal,payload["store_id"]);typ=ITEM_TYPES[payload["item_type"]]
                    if not host.resolve_item(cur,legal,typ,payload["item_id"]):fail("UNKNOWN_ITEM","物品未核准。")
                    current=self.manager_location(legal,payload["store_id"],payload["item_type"],payload["item_id"])
                    if current["revision_id"]!=payload["base_revision"]:fail("STALE_BASELINE","位置已更新。")
                    loc=payload["location"]
                    path=[loc[k].strip() for k in LOCATION_KEYS[:-1] if loc.get(k,"").strip()]
                    if not path and loc.get("replacement_locations") is None:
                        fail("LOCATION_EMPTY","请填写实际位置；清空原位置必须明确提交清空操作。")
                    entries=[{"path":path,**({"note":loc["note"].strip()} if loc.get("note","").strip() else {})}] if path else []
                    old=current["existing_locations"]
                    if loc.get("replacement_locations") is not None:
                        entries=[{k:v for k,v in x.items() if v is not None} for x in loc["replacement_locations"]]
                        # Existing photo evidence can survive only for an identical confirmed location.
                        for entry in entries:
                            if entry.get("photo_ref") and entry not in old:fail("LOCATION_EVIDENCE_REQUIRED","新位置不能沿用旧照片作为证据。")
                    elif old and all(loc.get(k,"")==current.get(k,"") for k in LOCATION_KEYS):entries=old
                    elif entries:entries.extend(old[1:])
                    record.update(item_type=typ,locations=validate_locations(entries))
                elif kind=="premix":
                    host.require_store(cur,legal,payload["store_id"])
                    head=pg.recipe_head(cur,legal,product)
                    if not head or head!=payload["base_revision"]:fail("STALE_BASELINE","制作版本已更新，重新核验预调。")
                    cur.execute("SELECT document FROM catalog.knowledge_recipe_revision WHERE revision_id=%s",(head,))
                    doc=cur.fetchone()[0]
                    evidence=payload["premix_confirmation"]
                    if self.readiness_token(cur,legal,payload["store_id"],product,head)!=evidence["expected_readiness"]:
                        fail("STALE_BASELINE","该门店预调核验已更新，请重新读取。")
                    expiry=datetime.fromisoformat(evidence["valid_until"])
                    now=datetime.now(timezone.utc)
                    if expiry.tzinfo is None or expiry<=now:fail("BAD_EXPIRY","请填写实际未来有效期。")
                    if evidence["enabled"]:
                        if not doc["alternative_enabled"]:fail("PREMIX_DISABLED","总部未批准替代做法。")
                        needed={x["item_id"] for x in doc["methods"]["premix"]["inputs"] if x["item_type"]=="P"}
                        batches=evidence["batches"]
                        if len(batches)!=len(needed) or {x["item_id"] for x in batches}!=needed:fail("PREMIX_EVIDENCE_REQUIRED","逐一核验实际预调半成品。")
                        for x in batches:
                            exp=datetime.fromisoformat(x["expires_at"])
                            if not x["batch"].strip() or not x["label"].strip() or not x["storage_checked"] or exp.tzinfo is None or expiry>exp:fail("PREMIX_EVIDENCE_REQUIRED","核验批次、瓶签、存储条件和实际期限。")
                else:fail("BAD_KIND","未知制作资料变更。")
                return record
        value=create_idempotent_draft(root,legal,actor,RequestBody(request_id=payload["request_id"],payload=payload),build)
        return receipt(value,value["status"]!="PENDING_REVIEW")
    def manager_queue(self,legal,product,limit):
        from services.api.identity.hq_catalog_api import private_root,list_drafts
        rows=list_drafts(private_root(),legal)
        result=[]
        for row in rows:
            if not row["kind"].startswith("knowledge_") or row["record_id"]!=product:continue
            result.append({**receipt(row),"kind":row["kind"].removeprefix("knowledge_"),"label":product,"summary":row["reason"],"reason":row["reason"],"created_by":row["created_by"],"reviewed_by":row.get("reviewed_by"),"changes":[json.dumps(row.get("document") or row.get("locations") or row["knowledge"].get("premix_confirmation"),ensure_ascii=False)]})
        return result[:limit]
    def manager_decide(self,legal,actor,draft_id,payload):
        from services.api.identity.hq_catalog_api import private_root,save_json,now
        root=private_root()
        if not re.fullmatch(r"[0-9a-f]{32}",draft_id):fail("DRAFT_INVALID","审批编号无效。")
        fd=os.open(root/".review.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"r+") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            path=root/(draft_id+".json")
            if path.is_symlink() or not path.is_file():fail("DRAFT_NOT_FOUND","审批记录不存在。")
            d=json.loads(path.read_text(encoding="utf-8"))
            if d["legal_entity"]!=legal or not d["kind"].startswith("knowledge_") or d["record_id"]!=payload["product_id"]:fail("DRAFT_NOT_FOUND","审批范围不一致。")
            if d["created_by"]==actor:fail("SELF_REVIEW","禁止自行审核。")
            if d["status"]!=payload["expected_status"]:fail("STALE_REVIEW","审批进度已变化。")
            if payload["decision"]=="release":
                if d["reviewed_by"]!=actor or d["status"]!="REVIEWED_NOT_PUBLISHED":fail("REVIEWER_REQUIRED","须由实际独立审核人申请生效。")
                d.update(status="RELEASE_REQUESTED",release_requested_by=actor,release_requested_at=now())
            else:
                if d["status"]!="PENDING_REVIEW":fail("STALE_REVIEW","审核已处理。")
                if d["kind"] in ("knowledge_location","knowledge_premix") and payload["decision"]=="approve":
                    evidence=payload.get("physical_evidence","")
                    if len(evidence.strip())<8:fail("LOCATION_EVIDENCE_REQUIRED","请填写实际现场核验依据，不得仅写同意。")
                    d["physical_evidence"]=evidence
                d.update(status="REVIEWED_NOT_PUBLISHED" if payload["decision"]=="approve" else "REJECTED",reviewed_by=actor,reviewed_at=now(),review_reason=payload["reason"])
            save_json(path,d)
            return receipt(d)

def publish_knowledge(d):
    """Called exclusively from the existing root-controlled catalog release worker."""
    from bsv_hq_release import require_grants
    from bsv_catalog_import import _connect
    from bsv_catalog_live import require_live_layout,live_enabled
    require_grants(d)
    if not live_enabled():fail("MODULE_DISABLED","只允许实际正式发布器执行。")
    host=Host(load_scope(),d)
    legal=d["legal_entity"];product=d["record_id"];payload=d["knowledge"];revision=str(UUID(d["id"]))
    author=Access(d["created_by"],legal,frozenset(),frozenset({"knowledge.recipe.draft"}))
    reviewer=Access(d["reviewed_by"],legal,frozenset(host.scope["stores"]),frozenset({"knowledge.recipe.review","knowledge.location.verify","knowledge.premix.verify"}))
    with _connect() as conn:
        require_live_layout(conn)
        with conn.cursor() as cur:
            cur.execute("LOCK TABLE catalog.active_content IN SHARE MODE")
            cur.execute("SELECT event_type,legal_entity_id,actor,evidence FROM audit.knowledge_activation_event WHERE draft_id=%s",(d["id"],))
            previous=cur.fetchone()
            if previous:
                if previous[1]!=legal or previous[2]!=d["reviewed_by"] or previous[3].get("request")!=payload:
                    fail("IDEMPOTENCY_CONFLICT","历史审批回执与本次申请不一致。")
                return {"status":"KNOWLEDGE_ACTIVE","draft_id":d["id"],"revision_id":revision,"replayed":True}
            if d["kind"]=="knowledge_recipe":
                pg.publish_recipe(cur,author=author,reviewer=reviewer,entity=legal,product=product,document=d["document"],revision_id=revision,expected_head=parse_head(payload["base_revision"]),source_sha=d["baseline_sha256"],dependency_sha=d["dependency_sha256"],approval_ref=d["id"],host=host)
            elif d["kind"]=="knowledge_location":
                pg.publish_location(cur,verifier=reviewer,entity=legal,store=payload["store_id"],item_type=d["item_type"],item_id=payload["item_id"],locations=d["locations"],revision_id=revision,expected_head=parse_head(payload["base_revision"]),evidence_ref=d["id"],host=host)
            elif d["kind"]=="knowledge_premix":
                # A lost worker response is recovered by the atomic audit receipt;
                # never replay an older confirmation over a newer one.
                cur.execute("SELECT 1 FROM audit.knowledge_activation_event WHERE draft_id=%s AND event_type='knowledge.premix.confirmed'",(d["id"],))
                if not cur.fetchone():
                    evidence=payload["premix_confirmation"]
                    pg.lock(cur,'knowledge-recipe',legal,product)
                    if KnowledgeBackend().readiness_token(cur,legal,payload["store_id"],product,payload["base_revision"])!=evidence["expected_readiness"]:
                        fail("STALE_BASELINE","该门店预调核验已更新，旧审批不得覆盖。")
                    pg.confirm_premix(cur,verifier=reviewer,entity=legal,store=payload["store_id"],product=product,revision_id=payload["base_revision"],enabled=evidence["enabled"],valid_until=datetime.fromisoformat(evidence["valid_until"]),evidence_ref=d["id"],host=host)
            else:fail("BAD_KIND","未知知识发布类型。")
    return {"status":"KNOWLEDGE_ACTIVE","draft_id":d["id"],"revision_id":revision}
