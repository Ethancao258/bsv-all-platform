"""HQ catalog candidate: one identity, one verified source, no live writes.
All draft records are private workflow artifacts, not a second product master.
"""
from __future__ import annotations
import fcntl
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from fastapi import Request, HTTPException
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, ConfigDict

# Reuse the PR40/42 modules exactly as the POS process imports them.
POS = Path(__file__).resolve().parents[1] / "bsv1"
if str(POS) not in sys.path:
    sys.path.insert(0, str(POS))

LIMIT = 4 * 1024 * 1024
ACTIONS = {"read": "hq.catalog.read", "draft": "hq.catalog.draft", "review": "hq.catalog.review", "release":"hq.catalog.release.request"}
SAFE_FIELDS = {"商品名称", "半成品名称", "物料名称", "套餐名称", "商品ID", "半成品ID",
               "物料ID", "套餐ID", "门店ID", "配方文字", "完整制作步骤",
               "制作时长（秒）", "销售系列", "标注售价", "核准售价", "币种",
               "销售渠道", "生效日期", "失效日期", "工序名称", "记录名称", "报价名称",
               "出品关联ID", "投入物料ID", "投料数量", "投料单位", "配方文字｜制作记录",
               "完整制作步骤｜制作记录", "计价单位", "包装量", "包装单位", "保质期", "储存条件",
               "运输条件", "套餐包含内容", "完整商品文案", "门店差异文案", "标注原价",
               "区域参考售价", "核心参考售价", "规格量", "规格单位", "售卖扣减量",
               "英文名称", "产品故事", "风味描述", "过敏原", "酒精属性", "成品图文件名",
               "L1","L2","L3","L4","展示风味说明","风味标签","杯具","操作方式","份量","份量单位"}
# Photo identifiers are readable, but direct replacement must wait for the
# approved managed asset workflow. Existing workbook import is a separate contract.
EDIT_FIELDS = SAFE_FIELDS - {"商品ID", "半成品ID", "物料ID", "套餐ID", "门店ID", "成品图文件名"}

def registered_fields(prefix, confidential=False):
    from bsv_hq_workbook_package import MAIN,table_specs
    permissions={"PUBLIC","INTERNAL"} | ({"CONFIDENTIAL"} if confidential else set())
    return {s["source_header"] for _,s in table_specs()[MAIN[prefix]] if s["permission_class"] in permissions}

def editable_fields(prefix):
    fields=EDIT_FIELDS | ({"商品ID","门店ID"} if prefix=="Q" else set())
    return fields & registered_fields(prefix,True)
PREFIXES = "CPMKRQT"
HEX = re.compile(r"[0-9a-f]{64}")
DRAFT_ID = re.compile(r"[0-9a-f]{32}")

class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    baseline_sha256: str
    kind: str
    domain: str = ""
    record_id: str = ""
    fields: dict[str, str] = Field(default_factory=dict)
    reason: str = Field(min_length=8, max_length=500)
    request_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    expected_actor: str | None = Field(default=None,max_length=80)

class ProductPhotoUpload(BaseModel):
    model_config=ConfigDict(extra="forbid")
    baseline_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    record_id: str = Field(pattern=r"^C[0-9]{6}$")
    reason: str = Field(min_length=8,max_length=500)
    content_base64: str = Field(max_length=3733336)
    request_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    expected_actor: str = Field(max_length=80)

class MenuCopyPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    baseline_sha256: str
    record_id: str
    fields: dict[str, str] = Field(default_factory=dict)

class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: str
    reason: str = Field(min_length=8, max_length=500)

def fail(code, message, status=409):
    raise HTTPException(status, detail={"code": code, "message": message})

def now():
    return datetime.now(timezone.utc).isoformat()

def private_root():
    raw = os.getenv("BSV_IMPORT_ROOT", "")
    root = Path(raw)
    if not raw or not root.is_absolute() or root.is_symlink() or not root.is_dir():
        fail("IMPORT_ROOT_REQUIRED", "请配置已有受控私有导入目录。", 503)
    st = root.stat()
    if st.st_uid != os.geteuid() or st.st_mode & 0o077:
        fail("IMPORT_ROOT_PERMISSIONS", "导入目录权限不符合要求。", 503)
    folder = root / "hq-catalog-drafts"
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink() or not folder.is_dir() or folder.stat().st_uid != os.geteuid() or folder.stat().st_mode & 0o077:
        fail("IMPORT_ROOT_PERMISSIONS", "草稿目录权限异常。", 503)
    return folder

def active_source():
    from bsv_catalog_config import get_excel_path
    from bsv_hq_ids import repository
    dsn = os.getenv("BSV_HQ_CATALOG_READ_DB_URL", "").strip()
    if not dsn or not os.getenv("BSV_CATALOG_DIR"):
        fail("SOURCE_NOT_CONFIGURED", "未接通经批准的PG目录及原始Excel版本。", 503)
    try:
        # Dedicated read-only connection alias to the same registered central DB;
        # never change the identity.A URL or silently fall back to another database.
        source=repository().source()
        digest=source["sha256"]
        if not HEX.fullmatch(digest):fail("SOURCE_UNAVAILABLE","活动版本异常。",503)
        local=Path(os.getenv("BSV_IMPORT_ROOT",""))/"hq-catalog-drafts"/(digest+".xlsx")
        managed=Path(os.environ["BSV_CATALOG_DIR"])/"versions"/(digest+".xlsx")
        path=next((p for p in (local,managed) if p.is_file() and not p.is_symlink()),None)
        if path is None:path=get_excel_path()
        if not HEX.fullmatch(digest) or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            fail("STALE_BASELINE", "Excel与PG活动版本不一致。", 409)
        return path, digest
    except HTTPException:
        raise
    except Exception:
        fail("SOURCE_UNAVAILABLE", "无法核验当前活动目录版本。", 503)

def rows_for(path):
    from bsv_v9_import import unpack_v9
    rows, _, _, _ = unpack_v9(path)
    return rows

def visible_record(row, prefix, confidential=False):
    allowed=registered_fields(prefix,confidential)
    return {"id": row["id"], "name": str(row.get("name") or row["id"]),
            "fields": {k:v for k,v in row["fields"].items() if k in SAFE_FIELDS and k in allowed}}

def check_draft(body, rows, active):
    if body.baseline_sha256 != active:
        fail("STALE_BASELINE", "活动版本已更新，请刷新后重新提交。")
    if body.kind not in {"create", "edit", "retire", "rollback", "sale"}:
        fail("BAD_KIND", "未知变更类型。", 422)
    if body.kind=="sale":
        from bsv_catalog_live import live_enabled
        from bsv_v9_import import cents_from_price
        if not live_enabled() or body.domain!="C" or body.record_id or not 1<=len(body.fields)<=500:
            fail("SALE_DISABLED","正式销售权限尚未启用或商品范围无效。",403)
        current={r["id"]:r for r in rows["C_现场成品"]}
        for key,action in body.fields.items():
            if key not in current or action not in {"LIST","UNLIST"}:
                fail("BAD_SALE_ITEM","商品不存在或上下架动作错误。",422)
            if action=="LIST" and not cents_from_price(current[key]["fields"].get("标注售价")):
                fail("PRICE_REQUIRED","上架必须有正金额AJ售价。",422)
        return
    if body.kind == "rollback":
        if not HEX.fullmatch(body.record_id) or body.record_id == active or body.fields or body.domain:
            fail("BAD_TARGET", "请填写不同于当前版本的目标SHA。", 422)
        return
    if body.domain == "T":
        fail("STORE_READ_ONLY", "门店主数据只能由原组织管理模块维护。", 403)
    if body.domain not in tuple(PREFIXES):
        fail("BAD_DOMAIN", "资料分类无效。", 422)
    if "成品图文件名" in body.fields:
        fail("PHOTO_WORKFLOW_REQUIRED","原出品图可查看；替换须经正式图片维护流程。",422)
    if "制作时长（秒）" in body.fields:
        seconds=body.fields["制作时长（秒）"].strip()
        if not re.fullmatch(r"[0-9]{1,16}",seconds) or int(seconds)>9007199254740991:
            fail("INVALID_DURATION","制作时长请填写非负整数秒，例如30。",422)
    if len(body.fields) > 30 or any(k not in editable_fields(body.domain) or not v.strip() or len(v)>4000 for k,v in body.fields.items()):
        fail("BAD_FIELDS", "包含未开放、空白或过长字段。", 422)
    page = next((v for k,v in rows.items() if k.startswith(body.domain+"_")), [])
    if body.kind == "create":
        name_field = {"C":"商品名称", "P":"半成品名称", "M":"物料名称", "K":"套餐名称", "R":"记录名称", "Q":"报价名称"}[body.domain]
        if body.record_id or not body.fields.get(name_field, "").strip():
            fail("ID_ALLOCATION_REQUIRED", "新增须填写名称，永久编号由后台分配。", 422)
        required={"R":{"出品关联ID","投入物料ID","投料数量","投料单位"},"Q":{"商品ID","门店ID","核准售价","币种"}}.get(body.domain,set())
        if not required.issubset(body.fields):fail("REQUIRED_FIELDS","缺少关联、数量或报价必需字段。",422)
    else:
        if not re.fullmatch(body.domain+r"\d{6}", body.record_id) or not any(x["id"]==body.record_id for x in page):
            fail("RECORD_NOT_FOUND", "未找到当前版本的固定编号。", 404)
        if body.kind == "edit":
            target = next(x for x in page if x["id"]==body.record_id)
            if not body.fields or any(k not in target["fields"] for k in body.fields):
                fail("FIELD_NOT_REGISTERED", "请选择现有资料的已登记字段。", 422)
            if body.domain in {"C","K"}:
                from bsv_upm_menu_copy import check_copy_edit
                try:check_copy_edit(rows,body.record_id,body.fields)
                except (ValueError,KeyError,StopIteration) as exc:
                    if str(exc)=="MIXED_COPY_EDIT":
                        fail("MIXED_COPY_EDIT","请将顾客文案与制作、价格等资料分开提交。",422)
                    if str(exc)=="COMMERCIAL_COPY_EDIT":
                        fail("COMMERCIAL_COPY_EDIT","套餐简介可以独立修改；套餐内容、可选项和购买须知须保留原文，等待独立销售审批。",422)
                    fail("MENU_PREVIEW_INVALID","文案无法按正式菜单规则生成；请核对简介及内部资料。",422)
        elif body.fields:
            fail("BAD_FIELDS", "退役只提交申请，不直接删除资料。", 422)

def scan(content):
    # Approved administrator-provisioned scanner; no client-controlled commands.
    executable = Path(os.getenv("BSV_HQ_CATALOG_SCANNER", ""))
    if not executable.is_absolute() or executable.is_symlink() or not executable.is_file():
        fail("SCAN_REQUIRED", "上传扫描器尚未配置，文件没有保存。", 503)
    st = executable.stat()
    if st.st_uid not in {0, os.geteuid()} or st.st_mode & 0o022:
        fail("SCAN_REQUIRED", "扫描器权限异常。", 503)
    with tempfile.TemporaryDirectory(prefix="bsv-hq-scan-") as tmp:
        file = Path(tmp) / "candidate.xlsx"
        file.write_bytes(content)
        try:
            result = subprocess.run([str(executable), str(file)], stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, env={"PATH":"/usr/bin:/bin","LANG":"C.UTF-8"}, timeout=30, check=False)
        except (OSError, subprocess.TimeoutExpired):
            fail("SCAN_UNAVAILABLE", "文件扫描失败，未保存。", 503)
        if result.returncode:
            fail("SCAN_REJECTED", "文件未通过安全扫描。", 422)

def inspect_upload(content, path, digest):
    from bsv_catalog_workbook_preview import preview_workbook
    import zipfile
    from xml.etree import ElementTree
    scan(content)
    try:
        result = preview_workbook(content, path, digest)
        from bsv_hq_sale_gate import validate_raw_change,detailed_changes
        with tempfile.TemporaryDirectory(prefix="bsv-hq-gate-") as temp:
            candidate=Path(temp)/"candidate.xlsx";candidate.write_bytes(content)
            gate=validate_raw_change(path,candidate)
            details=detailed_changes(path,candidate)
    except (ValueError, KeyError, AssertionError, zipfile.BadZipFile, ElementTree.ParseError):
        fail("WORKBOOK_INVALID", "Excel模板、固定ID或工作簿结构异常，请检查七表。", 422)
    # Do not expose raw protected field values or import warnings that may include them.
    changes = result.get("changes", {})
    safe_changes = {}
    for key in ("added", "modified", "pending_retire"):
        safe_changes[key] = [{k:v for k,v in x.items() if k in {"sheet","record_id","changed_fields","status"}}
                             for x in changes.get(key, [])]
    safe_changes["formula_cells"] = changes.get("formula_cells", [])
    safe_changes["bundle_aux_changed"]=gate["bundle_aux_changed"]
    safe_changes["cell_review"]=details
    return {"status": result["status"], "source_sha256": result["source_sha256"],
            "baseline_sha256": digest, "schema_compatible": result.get("schema_compatible", False),
            "changes": safe_changes, "write_performed": False,
            "review_ready": result.get("content_contract_compatible", False)
                            and not safe_changes["pending_retire"] and not safe_changes["formula_cells"]
                            and not details["blocked_count"] and not details["truncated"],
            "activation": ("PRODUCTION" if os.getenv("BSV_APP_ENV")=="production" else "ISOLATED_RAW_ONLY")}

def save_json(path, value):
    fd, temp = tempfile.mkstemp(prefix=".draft-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(value, out, ensure_ascii=False, sort_keys=True)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, path)
        parent_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(parent_fd)
        finally:
            os.close(parent_fd)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)

def new_draft(root, entity, actor, payload, *, key=None):
    key = key or uuid.uuid4().hex
    data = {"id": key, "legal_entity": entity, "created_by": actor, "created_at": now(),
            "status": "PENDING_REVIEW", **payload}
    save_json(root / (key+".json"), data)
    return data

def request_key(entity, actor, request_id):
    if not DRAFT_ID.fullmatch(request_id):fail("REQUEST_INVALID","提交编号格式无效。",422)
    return hashlib.sha256(json.dumps([entity, actor, request_id], separators=(",", ":")).encode()).hexdigest()[:32]

def request_receipt(root, entity, actor, request_id, *, abandon=False):
    """Serialize lookup/cancellation with creation; a late POST cannot resurrect an abandoned request."""
    key=request_key(entity,actor,request_id)
    fd=os.open(root/".create.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"r+") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        file=root/(key+".json")
        tombstone=root/(key+".abandoned")
        if file.is_symlink() or tombstone.is_symlink():fail("REQUEST_CONFLICT","提交记录异常。")
        if file.exists():
            data=json.loads(file.read_text(encoding="utf-8"))
            if (data.get("legal_entity"),data.get("created_by"),data.get("request_id"))!=(entity,actor,request_id):
                fail("REQUEST_CONFLICT","提交记录不一致。")
            return {"status":"RECORDED","draft_id":key}
        if tombstone.exists():return {"status":"ABANDONED"}
        if abandon:
            save_json(tombstone,{"request_id":request_id,"legal_entity":entity,"created_by":actor,"created_at":now()})
            return {"status":"ABANDONED"}
        return {"status":"NOT_FOUND"}

def create_idempotent_draft(root, entity, actor, body, build):
    """Reserve one durable draft for a request, including retries after a lost response.
    Use the existing private draft authority, never an additional database.
    Authorization must have been rechecked by the caller before receipt lookup.
    """
    request_id = body.request_id
    if not request_id:
        return new_draft(root, entity, actor, build())
    canonical = json.dumps(body.model_dump(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    fingerprint = hashlib.sha256(canonical.encode()).hexdigest()
    key = request_key(entity,actor,request_id)
    fd = os.open(root / ".create.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        file = root / (key + ".json")
        if file.is_symlink():
            fail("REQUEST_CONFLICT", "请求记录异常，请联系总部。")
        if file.exists():
            data = json.loads(file.read_text(encoding="utf-8"))
            if (data.get("legal_entity") != entity or data.get("created_by") != actor
                    or data.get("request_id") != request_id or data.get("request_fingerprint") != fingerprint):
                fail("REQUEST_CONFLICT", "此提交编号已用于不同内容，请核对审批记录。")
            return data
        tombstone=root/(key+".abandoned")
        if tombstone.is_symlink():fail("REQUEST_CONFLICT","提交记录异常。")
        if tombstone.exists():fail("REQUEST_ABANDONED","此提交已安全取消，请重新填写并提交。",409)
        payload = build()
        payload.update(request_id=request_id, request_fingerprint=fingerprint)
        return new_draft(root, entity, actor, payload, key=key)

def list_drafts(root, entity):
    output = []
    for file in root.glob("*.json"):
        if file.is_symlink() or not DRAFT_ID.fullmatch(file.stem):
            continue
        data = json.loads(file.read_text(encoding="utf-8"))
        if data.get("legal_entity") == entity:
            receipt=root/(file.stem+".release.json")
            if receipt.is_file() and not receipt.is_symlink():
                result=json.loads(receipt.read_text(encoding="utf-8"))
                if result.get("draft_id")==data["id"] and result.get("status") in {"RAW_REVISION_ACTIVE","SALE_ACTIVE","RELEASE_BLOCKED","RELEASE_RECONCILIATION_REQUIRED","KNOWLEDGE_ACTIVE"}:
                    data["release_result"]=result
                    data["status"]=result["status"]
            output.append(data)
    return sorted(output, key=lambda x:x["created_at"], reverse=True)

def unified_manager_target(params):
    # Only known fixed IDs and create-domain choices, never arbitrary redirect URLs.
    from urllib.parse import urlencode
    values=[params.get(k) for k in ("product","product_id","id") if params.get(k)]
    if values and len(set(values))==1 and re.fullmatch(r"[CPK][0-9]{6}",values[0]):
        return "/hq/catalog?"+urlencode({"product":values[0]})
    if not values and params.get("new") in {"C","P","K"}:
        return "/hq/catalog?"+urlencode({"new":params.get("new")})
    return "/hq/catalog"

def product_draft_matches(row,record_id):
    return row.get("record_id")==record_id or (row.get("kind")=="sale" and record_id in (row.get("fields") or {}))

def product_workflow_rows(rows,record_id):
    from bsv_upm_menu_copy import COPY_INPUTS
    result=[]
    for row in rows:
        if not product_draft_matches(row,record_id):continue
        kind=row.get("kind","");fields=set(row.get("fields") or {})
        channel="销售" if kind=="sale" else "制作知识" if kind.startswith("knowledge_") else "图片" if row.get("managed_photo") else "顾客文案" if kind=="edit" and fields and fields<=COPY_INPUTS.get(record_id[0],frozenset()) else "资料"
        result.append({"id":row["id"],"channel":channel,"status":row.get("status","UNKNOWN")})
    return result

def public_product_readback(data,record_id):
    if not isinstance(data,dict) or data.get("schema")!="bsv.public-menu.v2" or not isinstance(data.get("items"),list):
        raise ValueError("invalid public menu")
    rows=[x for x in data["items"] if isinstance(x,dict) and x.get("product_id")==record_id]
    if len(rows)>1:raise ValueError("ambiguous public product")
    item=None
    if rows:
        row=rows[0]
        if row.get("kind")!=("prepared" if record_id[0]=="C" else "bundle"):raise ValueError("public kind mismatch")
        item={k:v for k in ("name","name_en","flavor","public_flavor","story","description","photo") if isinstance((v:=row.get(k)),str)}
        price=row.get("reference_price")
        if isinstance(price,dict):
            item["reference_price"]={k:price[k] for k in ("amount","currency") if k in price and type(price[k]) in (str,int,float)}
    return {"item":item,"sale_release_id":data.get("sale_release_id"),"source_sha256":data.get("source_sha256")}

def review_draft(root, key, entity, actor, body, active):
    if not DRAFT_ID.fullmatch(key) or body.decision not in {"approve","reject"}:
        fail("INVALID_REVIEW", "审核动作或草稿编号无效。", 422)
    lock = root / ".review.lock"
    fd = os.open(lock, os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        file = root / (key+".json")
        if not file.is_file() or file.is_symlink():
            fail("NOT_FOUND", "未找到草稿。", 404)
        data = json.loads(file.read_text(encoding="utf-8"))
        if data.get("legal_entity") != entity:
            fail("NOT_FOUND", "未找到草稿。", 404)
        if data.get("kind","").startswith("knowledge_"):
            fail("KNOWLEDGE_ROUTE_REQUIRED","请在制作知识审批中处理。",403)
        if data["created_by"] == actor:
            fail("SEPARATION_OF_DUTIES", "不得审核本人提交的草稿。", 403)
        if data["status"] != "PENDING_REVIEW":
            fail("ALREADY_REVIEWED", "草稿已经审核。")
        if data["baseline_sha256"] != active:
            fail("STALE_BASELINE", "活动版本已变更，须重新预览。")
        if body.decision=="approve" and data.get("managed_photo"):
            from bsv_product_media import draft_bytes
            try:draft_bytes(root,data)
            except (ValueError,OSError):fail("PHOTO_UNAVAILABLE","审核图片无法核验，请勿批准。",409)
        data.update(status="REVIEWED_NOT_PUBLISHED" if body.decision=="approve" else "REJECTED",
                    reviewed_by=actor, reviewed_at=now(), review_reason=body.reason)
        save_json(file, data)
        return data

def entry_readiness(path):
    # Read-only checks. Do not allocate an ID or infer approval from a UI setting.
    from bsv_hq_ids import allocation_readiness
    from bsv_catalog_workbook_preview import _formula_index
    mode="BLOCKED"
    try:
        mode=allocation_readiness(private_root())
        id_ready=True
    except (ValueError,OSError,HTTPException):id_ready=False
    try:
        formulas=bool(_formula_index(path))
        p=Path(os.getenv("BSV_HQ_CATALOG_RECALCULATOR",""))
        recalc_ready=not formulas or (p.is_absolute() and not p.is_symlink() and p.is_file() and p.stat().st_uid==0 and not p.stat().st_mode&0o022 and os.access(p,os.X_OK))
    except (ValueError,OSError):recalc_ready=False
    # Configured is not tested or production-approved. Never claim automatic release.
    return {"id_ready":id_ready,"id_mode":mode,"recalculator_configured":bool(recalc_ready),"release_verified":False}

def install_catalog_routes(app, router, settings, grant_guard, person_for_subject, hq):
    def actor(request, action):
        from bsv_catalog_live import live_enabled
        if (settings.env!="isolated" and not live_enabled()) or os.getenv("BSV_HQ_CATALOG_ENABLE") != "1":
            fail("MODULE_DISABLED", "商品中心尚未获准启用。", 503)
        entity = os.getenv("BSV_HQ_CATALOG_LEGAL_ENTITY_ID", "")
        if not entity:
            fail("SCOPE_REQUIRED", "总部法人范围尚未配置。", 503)
        with router.session() as db:
            subject = grant_guard(request, db, ACTIONS[action], entity)
            if action in {"draft","review","release"}:grant_guard(request,db,"hq.catalog.confidential",entity)
            person = person_for_subject(db, subject)
            if not person:
                fail("AUTH_REQUIRED", "需要统一人员身份。", 403)
            return entity, person.tr_code

    def can_action(request,entity,action):
        from domains.workforce.identity.core import DomainError
        with router.session() as db:
            try:grant_guard(request,db,action,entity)
            except DomainError as exc:
                if exc.status==403:return False
                raise
            return True

    def require_sale_action(request,entity):
        if not can_action(request,entity,"hq.catalog.sale"):fail("SALE_FORBIDDEN","需要总部销售上架权限。",403)

    @app.get("/recipes/manage/", include_in_schema=False)
    @app.get("/recipes/manage", include_in_schema=False)
    def unified_manager_alias(request:Request):
        # Only route here after the existing production executor has verified
        # actual data migration, one write authority and the old nginx location.
        if os.getenv("BSV_HQ_UNIFIED_MANAGER_ENTRY")!="1":
            fail("MANAGER_ALIAS_NOT_ENABLED","旧入口尚未正式接管。",503)
        from fastapi.responses import RedirectResponse
        return RedirectResponse(unified_manager_target(request.query_params),status_code=302,headers={"Cache-Control":"no-store"})

    @app.get("/hq/catalog", include_in_schema=False)
    def page():
        # Shell contains no sensitive data; all APIs require live authorization.
        return FileResponse(hq / "catalog.html")

    @app.get("/hq-assets/catalog.js", include_in_schema=False)
    def js():
        from fastapi.responses import Response
        original = (hq / "catalog.js").read_bytes()
        extension = (hq / "r5-sale-check.js").read_bytes()
        return Response(original + b"\n" + extension, media_type="text/javascript", headers={"Cache-Control":"no-store"})

    @app.get("/hq-assets/catalog.css", include_in_schema=False)
    def css():
        return FileResponse(hq / "catalog.css", media_type="text/css")

    @app.get("/api/v1/hq/catalog/status", include_in_schema=False)
    def status(request: Request):
        entity, tr = actor(request, "read")
        path, digest = active_source()
        rows = rows_for(path)
        return {"actor":tr, "legal_entity":entity, "active_sha256":digest,
                "counts":{k[0]:len(v) for k,v in rows.items()},
                "entry_readiness":entry_readiness(path),
                "capabilities":{**{k:can_action(request,entity,a) and can_action(request,entity,"hq.catalog.confidential") for k,a in ACTIONS.items() if k!="read"}, "sale":os.getenv("BSV_APP_ENV")=="production" and can_action(request,entity,"hq.catalog.sale")},
                "product_photo_ready":__import__("bsv_product_media").readiness(),
                "unified_manager_entry":os.getenv("BSV_HQ_UNIFIED_MANAGER_ENTRY")=="1",
                "activation":("PRODUCTION" if os.getenv("BSV_APP_ENV")=="production" else "ISOLATED_RAW_ONLY")}

    @app.get("/api/v1/hq/catalog/records", include_in_schema=False)
    def records(request: Request, domain: str="C", q: str="", offset: int=0):
        entity,_=actor(request, "read")
        confidential=can_action(request,entity,"hq.catalog.confidential")
        if domain not in tuple(PREFIXES) or len(q)>100 or not 0<=offset<=100000:
            fail("BAD_QUERY", "筛选参数无效。", 422)
        path, digest = active_source()
        data = next(v for k,v in rows_for(path).items() if k.startswith(domain+"_"))
        q = q.casefold()
        data = [visible_record(x,domain,confidential) for x in data]
        search_fields = ("英文名称", "销售系列", "L1", "L2", "L3", "L4", "风味标签", "展示风味说明", "门店ID")
        data = [x for x in data if any(q in str(value or "").casefold() for value in
                (x["id"], x["name"], *(x["fields"].get(k) for k in search_fields)))]
        return {"active_sha256":digest, "total":len(data), "items":data[offset:offset+100], "editable_fields":sorted(editable_fields(domain)) if confidential and domain!="T" and can_action(request,entity,"hq.catalog.draft") else []}

    @app.get("/api/v1/hq/catalog/product-workflow", include_in_schema=False)
    def product_workflow(request:Request,record_id:str):
        entity,_=actor(request,"draft")
        if not re.fullmatch(r"[CPK][0-9]{6}",record_id):
            fail("BAD_QUERY","请选择正式商品编号。",422)
        _,digest=active_source()
        result=product_workflow_rows(list_drafts(private_root(),entity),record_id)
        _,after=active_source()
        if after!=digest:fail("STALE_BASELINE","查询期间活动版本改变，请重新核对。")
        return {"active_sha256":digest,"items":result}

    @app.get("/api/v1/hq/catalog/product-public-readback", include_in_schema=False)
    def product_public_readback(request:Request,record_id:str):
        actor(request,"draft")
        if not re.fullmatch(r"[CK][0-9]{6}",record_id):
            fail("BAD_QUERY","请选择正式成品或套餐。",422)
        url=os.getenv("BSV_HQ_PUBLIC_MENU_READBACK_URL","").strip()
        if not url:fail("PUBLIC_READBACK_NOT_CONFIGURED","尚未登记正式顾客酒单HTTPS数据入口。",503)
        from bsv_upm_menu_publish import live_readback
        try:result=public_product_readback(live_readback(url),record_id)
        except (ValueError,OSError,KeyError,TypeError):fail("PUBLIC_READBACK_UNAVAILABLE","无法核验正式顾客酒单。",503)
        return {**result,"observed_at":now()}

    @app.get("/api/v1/hq/catalog/product-links", include_in_schema=False)
    def product_links(request:Request,record_id:str):
        actor(request,"draft")
        if not re.fullmatch(r"[CPK][0-9]{6}",record_id):
            fail("BAD_QUERY","请选择正式商品编号。",422)
        from bsv_hq_ids import repository
        from bsv_catalog_live import live_enabled
        if not live_enabled():fail("SOURCE_NOT_CONFIGURED","正式目录尚未接通。",503)
        path,digest=active_source()
        rows=rows_for(path)
        if not any(r["id"]==record_id for key,group in rows.items() if key.startswith(record_id[0]+"_") for r in group):
            fail("NOT_FOUND","商品不在当前正式目录。",404)
        with repository()._connection(confidential=True) as conn,conn.cursor() as cur:
            cur.execute("SELECT source_sha256 FROM catalog.active_content WHERE singleton_id=1")
            current=cur.fetchone()
            if not current or current[0].strip()!=digest:fail("STALE_BASELINE","正式主库版本已更新。")
            column="slot_bundle_id" if record_id.startswith("K") else "candidate_product_id"
            cur.execute("SELECT s.slot_bundle_id,b.name_zh,s.slot_name,s.quantity,s.candidate_product_id FROM catalog.bundle_slot s JOIN catalog.bundle b ON b.bundle_id=s.slot_bundle_id AND b._source_sha256=s._source_sha256 WHERE s."+column+"=%s AND s._source_sha256=%s ORDER BY s.slot_bundle_id,s.slot_number,s.slot_row_id",(record_id,digest))
            items=[{"bundle_id":r[0],"name":r[1],"slot_name":r[2],"quantity":str(r[3]) if r[3] is not None else None,"candidate_id":r[4]} for r in cur.fetchall()]
            cur.execute("SELECT count(*) FROM catalog.bundle_slot WHERE _source_sha256=%s AND (candidate_product_id IS NULL OR btrim(candidate_product_id)='')"+(" AND slot_bundle_id=%s" if record_id.startswith("K") else ""),(digest,record_id) if record_id.startswith("K") else (digest,))
            unresolved=cur.fetchone()[0]
        _,after=active_source()
        if after!=digest:fail("STALE_BASELINE","查询期间正式目录更新，请刷新。")
        return {"active_sha256":digest,"items":items,"unresolved_slots":unresolved,"status":"REGISTERED_LINKS_ONLY"}

    @app.get("/api/v1/hq/catalog/product-media-audit", include_in_schema=False)
    def product_media_audit(request:Request):
        actor(request,"draft")
        from bsv_product_media import inventory,readiness
        path,digest=active_source()
        result=inventory(rows_for(path))
        _,after=active_source()
        if after!=digest:fail("STALE_BASELINE","盘点期间商品资料更新，请重新核对。")
        return {**result,"source_sha256":digest,"upload_configured":readiness(),"status":"ACTIVE_SOURCE_READ_ONLY"}

    @app.get("/api/v1/hq/catalog/knowledge-worklist", include_in_schema=False)
    def knowledge_worklist(request:Request,offset:int=0):
        from domains.workforce.identity.core import DomainError
        if not 0<=offset<=100000:fail("BAD_QUERY","分页参数错误。",422)
        try:entity,tr=actor(request,"draft")
        except DomainError as exc:
            if exc.status!=403:raise
            entity,tr=actor(request,"review")
        result=[]
        for d in list_drafts(private_root(),entity):
            if d.get("kind") not in {"knowledge_recipe","knowledge_location","knowledge_premix"}:continue
            rid=d.get("record_id","");key=d.get("id","")
            if not re.fullmatch(r"[CPK]\d{6}",rid) or not re.fullmatch(r"[a-f0-9]{32}",key):continue
            status=d.get("status","")
            result.append({"id":key,"product_id":rid,"kind":d["kind"],"status":status,"created_by":d.get("created_by"),"reviewed_by":d.get("reviewed_by"),"reason":d.get("reason",""),"created_at":d.get("created_at",""),"can_review":status=="PENDING_REVIEW" and d.get("created_by")!=tr and can_action(request,entity,"hq.catalog.review"),"can_release":status=="REVIEWED_NOT_PUBLISHED" and d.get("reviewed_by")==tr and d.get("created_by")!=tr and can_action(request,entity,"hq.catalog.release.request")})
        return {"actor":tr,"total":len(result),"items":result[offset:offset+100]}

    @app.get("/api/v1/hq/catalog/product-completion", include_in_schema=False)
    def product_completion(request:Request):
        entity,_=actor(request,"draft")
        from bsv_hq_ids import repository
        from bsv_collab import _media_file
        from bsv_product_media import inventory
        from bsv_v9_import import cents_from_price
        path,baseline=active_source();pages=rows_for(path)
        photo={x["product_id"]:x for x in inventory(pages)["items"]}
        with repository()._connection(confidential=True) as conn,conn.cursor() as cur:
            cur.execute("SELECT source_sha256 FROM catalog.active_content WHERE singleton_id=1")
            active_row=cur.fetchone()
            if not active_row or active_row[0].strip()!=baseline:fail("STALE_BASELINE","正式资料已更新。",409)
            cur.execute("SELECT product_id FROM catalog.knowledge_recipe_head WHERE legal_entity_id=%s",(entity,))
            heads={x[0] for x in cur.fetchall()}
            cur.execute("SELECT output_product_id,output_semifinished_id,count(*) FROM catalog.recipe_step WHERE _source_sha256=%s GROUP BY output_product_id,output_semifinished_id",(baseline,))
            inputs={}
            for c,p,n in cur.fetchall():
                for ref in (c,p):
                    if ref:inputs[ref]=inputs.get(ref,0)+n
            cur.execute("SELECT slot_bundle_id,count(*) FROM catalog.bundle_slot WHERE _source_sha256=%s GROUP BY slot_bundle_id",(baseline,))
            slots=dict(cur.fetchall())
        items=[]
        for page,rows in pages.items():
            if page[0] not in "CPK":continue
            for row in rows:
                rid=row["id"];fields=row["fields"];domain=rid[0]
                flags=[];state=None;file_available=False
                if domain in "CP" and rid not in heads:flags.append("RECIPE_REVIEW")
                if domain in "CP" and not inputs.get(rid):flags.append("RECIPE_ROWS_MISSING")
                if domain=="K" and not slots.get(rid):flags.append("SLOTS_MISSING")
                if domain=="C":
                    state=photo[rid]["state"];file_available=_media_file(rid,fields.get("成品图文件名")) is not None
                    if state not in {"MANAGED_VERIFIED","LEGACY_AVAILABLE"}:flags.append("PHOTO_REVIEW")
                    if not file_available:flags.append("PHOTO_FILE_MISSING")
                    if cents_from_price(fields.get("标注售价")) is None:flags.append("PRICE_MISSING")
                items.append({"id":rid,"name":row["name"],"domain":domain,"issues":flags,"recipe_head_registered":rid in heads,"source_recipe_rows":inputs.get(rid,0),"slot_rows":slots.get(rid,0),"photo_state":state,"registered_file_available":file_available})
        _,after=active_source()
        if after!=baseline:fail("STALE_BASELINE","资料更新，请重新查询。",409)
        return {"source_sha256":baseline,"items":items,"total":len(items)}

    @app.get("/api/v1/hq/catalog/product-photo/{product}/reference-preview", include_in_schema=False)
    def reference_photo_preview(request:Request,product:str):
        actor(request,"draft")
        from fastapi.responses import Response
        from bsv_collab import _media_file
        from bsv_product_media import read_file
        import io
        if not re.fullmatch(r"C[0-9]{6}",product):fail("BAD_QUERY","请选择现场成品。",422)
        path,baseline=active_source()
        row=next((x for x in rows_for(path)["C_现场成品"] if x["id"]==product),None)
        if row is None:fail("NOT_FOUND","商品不存在。",404)
        try:
            file=_media_file(product,row["fields"].get("成品图文件名"))
            if not file:raise ValueError("no registered file")
            raw=read_file(file,12*1024*1024)
            from PIL import Image,ImageOps
            with Image.open(io.BytesIO(raw)) as img:
                if img.format not in {"JPEG","PNG","WEBP"} or getattr(img,"n_frames",1)!=1 or min(img.size)<1 or max(img.size)>8000 or img.width*img.height>16000000:raise ValueError("invalid dimensions or format")
                img.load();img=ImageOps.exif_transpose(img);img.thumbnail((720,720));img=img.convert("RGB");out=io.BytesIO();img.save(out,"JPEG",quality=80);raw=out.getvalue()
            if len(raw)>2*1024*1024:raise ValueError("large preview")
        except Exception:fail("PHOTO_UNAVAILABLE","登记图片不存在或无法安全预览。",404)
        _,after=active_source()
        if after!=baseline:fail("STALE_BASELINE","资料更新，请重新查询。",409)
        return Response(raw,media_type="image/jpeg",headers={"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff","Content-Security-Policy":"default-src 'none'"})

    @app.get("/api/v1/hq/catalog/product-photo/{product}/current", include_in_schema=False)
    def current_product_photo(request:Request,product:str):
        actor(request,"draft")
        from fastapi.responses import Response
        from bsv_product_media import eligible,read_file
        from bsv_collab import _media_file
        path,_=active_source()
        try:
            row=eligible(rows_for(path),product)
            file=_media_file(product,row["fields"].get("成品图文件名"))
            if file is None:raise ValueError("missing approved photo")
            raw=read_file(file,12*1024*1024)
            import mimetypes
            mime=mimetypes.guess_type(file.name)[0]
            if mime not in {"image/jpeg","image/png","image/webp"}:raise ValueError("invalid image")
        except (ValueError,OSError):fail("PHOTO_UNAVAILABLE","没有已核验的出品图。",404)
        return Response(raw,media_type=mime,headers={"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"})

    @app.post("/api/v1/hq/catalog/product-photo", include_in_schema=False)
    async def product_photo(request: Request):
        entity,tr=await run_in_threadpool(actor,request,"draft")
        if request.headers.get("content-type","").split(";")[0]!="application/json":
            fail("PHOTO_FORMAT","请使用商品图片上传入口。",415)
        content=bytearray()
        async for chunk in request.stream():
            if len(content)+len(chunk)>3800000:fail("PHOTO_SIZE","请选择2.8MB以内图片。",413)
            content.extend(chunk)
        from pydantic import ValidationError
        try:body=ProductPhotoUpload.model_validate_json(bytes(content))
        except ValidationError:fail("PHOTO_FORMAT","请核对图片、商品及修改理由。",422)
        if body.expected_actor!=tr:fail("ACTOR_CHANGED","请使用原账号提交。",403)
        if len(body.reason.strip())<8:fail("REASON_REQUIRED","请填写实际图片修改理由。",422)
        def submit():
            from bsv_product_media import configuration,checked_upload,replacement_eligible,stage
            root=private_root()
            def build():
                path,digest=active_source()
                if digest!=body.baseline_sha256:fail("STALE_BASELINE","商品资料已更新，请刷新后重新核对。")
                try:
                    row=replacement_eligible(rows_for(path),body.record_id)
                    _,scanner=configuration()
                    if "成品图文件名" not in registered_fields("C",True):raise ValueError("图片字段未登记")
                    photo=stage(root,checked_upload(body.content_base64,root,scanner))
                    if row["fields"].get("成品图文件名")==photo["filename"]:raise ValueError("该图片已正式关联")
                except (ValueError,OSError,ImportError) as exc:
                    fail("PHOTO_ADMISSION_BLOCKED","图片未提交：请核对图片格式、大小、正式审核状态及服务器图片配置。",422)
                return {"kind":"edit","domain":"C","record_id":body.record_id,"baseline_sha256":digest,
                        "fields":{"成品图文件名":photo["filename"]},"reason":body.reason,"managed_photo":photo}
            return create_idempotent_draft(root,entity,tr,body,build)
        return await run_in_threadpool(submit)

    @app.get("/api/v1/hq/catalog/drafts/{key}/photo", include_in_schema=False)
    def photo_preview(request:Request,key:str):
        from domains.workforce.identity.core import DomainError
        from fastapi.responses import Response
        from bsv_product_media import draft_bytes
        try:entity,tr=actor(request,"review")
        except DomainError as exc:
            if exc.status!=403:raise
            entity,tr=actor(request,"draft")
        root=private_root()
        if not DRAFT_ID.fullmatch(key):fail("NOT_FOUND","未找到图片审核记录。",404)
        path=root/(key+".json")
        if path.is_symlink() or not path.is_file():fail("NOT_FOUND","未找到图片审核记录。",404)
        data=json.loads(path.read_text(encoding="utf-8"))
        if data.get("legal_entity")!=entity or not data.get("managed_photo"):fail("NOT_FOUND","未找到图片审核记录。",404)
        try:raw=draft_bytes(root,data)
        except (ValueError,OSError):fail("PHOTO_UNAVAILABLE","暂存图片无法核验。",409)
        return Response(raw,media_type="image/jpeg",headers={"Cache-Control":"private, no-store","X-Content-Type-Options":"nosniff"})

    @app.post("/api/v1/hq/catalog/menu-copy-preview", include_in_schema=False)
    def menu_copy_preview(request: Request, body: MenuCopyPreview):
        actor(request,"draft")
        from bsv_upm_menu_copy import preview_item, check_copy_edit, COPY_INPUTS
        path,digest=active_source()
        if body.baseline_sha256!=digest:
            fail("STALE_BASELINE","活动版本已更新，请刷新后预览。")
        if not re.fullmatch(r"[CK][0-9]{6}",body.record_id):
            fail("BAD_DOMAIN","仅现场成品及套餐支持对客文案预览。",422)
        domain=body.record_id[0]
        if any(k not in COPY_INPUTS[domain] or k not in editable_fields(domain) or not v.strip() or len(v)>4000 for k,v in body.fields.items()):
            fail("BAD_FIELDS","包含未登记或不允许公开的文案字段。",422)
        try:
            rows=rows_for(path)
            check_copy_edit(rows,body.record_id,body.fields)
            item=preview_item(rows,body.record_id,body.fields)
        except (ValueError,KeyError,StopIteration) as exc:
            if str(exc)=="COMMERCIAL_COPY_EDIT":
                fail("COMMERCIAL_COPY_EDIT","套餐仅可修改简介；请恢复原套餐内容、可选项与购买须知。",422)
            fail("MENU_PREVIEW_INVALID","无法核验该产品的公开文案；请检查资料。",422)
        return {"item":item,"source_sha256":digest,"status":"PREVIEW_ONLY"}

    @app.post("/api/v1/hq/catalog/preview", include_in_schema=False)
    async def preview(request: Request):
        await run_in_threadpool(actor,request,"draft")
        if request.headers.get("content-type","").split(";")[0] != "application/octet-stream":
            fail("BAD_CONTENT_TYPE", "请选择.xlsx文件。", 415)
        content = bytearray()
        async for chunk in request.stream():
            content.extend(chunk)
            if len(content)>LIMIT:
                fail("TOO_LARGE", "当前网关上传上限4MiB。", 413)
        path, digest = await run_in_threadpool(active_source)
        return await run_in_threadpool(inspect_upload, bytes(content), path, digest)

    @app.post("/api/v1/hq/catalog/excel-drafts", include_in_schema=False)
    async def excel_draft(request: Request):
        entity,tr = await run_in_threadpool(actor,request,"draft")
        if request.headers.get("content-type","").split(";")[0] != "application/octet-stream":
            fail("BAD_CONTENT_TYPE", "请选择.xlsx文件。", 415)
        expected = request.query_params.get("sha","")
        baseline = request.query_params.get("baseline","")
        content = bytearray()
        async for chunk in request.stream():
            content.extend(chunk)
            if len(content)>LIMIT:
                fail("TOO_LARGE", "当前网关上传上限4MiB。", 413)
        def persist():
            path,digest = active_source()
            if baseline != digest or expected != hashlib.sha256(content).hexdigest():
                fail("STALE_PREVIEW", "文件或活动版本已变，请重新预览。")
            result = inspect_upload(bytes(content), path, digest)
            if result["status"]=="IDEMPOTENT_NOOP" or not result["review_ready"]:
                fail("PREVIEW_BLOCKED", "无变化或存在需处理的缺行、公式或模板变更。")
            root=private_root()
            file=root/(expected+".xlsx")
            try:
                fd=os.open(file,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
                with os.fdopen(fd,"wb") as out:
                    out.write(content);out.flush();os.fsync(out.fileno())
            except FileExistsError:
                if file.is_symlink() or hashlib.sha256(file.read_bytes()).hexdigest()!=expected:
                    fail("ARTIFACT_CONFLICT","候选文件冲突。")
            # serialize identical source+baseline submission and avoid duplicate queue entries.
            fd=os.open(root/".submit.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,"r+") as lock:
                fcntl.flock(lock,fcntl.LOCK_EX)
                for item in list_drafts(root,entity):
                    if item.get("kind")=="excel" and item.get("source_sha256")==expected and item.get("baseline_sha256")==baseline:
                        return item
                from bsv_hq_ids import allocate
                added=[x["record_id"] for x in result["changes"]["added"]]
                if added:
                    try:allocate(root,None,tr,{row["id"] for group in rows_for(path).values() for row in group},requested=added)
                    except ValueError:fail("ID_HISTORY_CONFLICT","上传含未核验或已使用的永久ID。")
                return new_draft(root,entity,tr,{"kind":"excel","baseline_sha256":baseline,
                    "source_sha256":expected,"preview":result,"reason":"Excel批量资料变更"})
        return await run_in_threadpool(persist)

    @app.get("/api/v1/hq/catalog/sales", include_in_schema=False)
    def sales(request:Request):
        entity,_=actor(request,"read");require_sale_action(request,entity)
        from bsv_catalog_live import live_enabled
        if not live_enabled():fail("SALE_DISABLED","正式销售模块未启用。",403)
        from bsv_hq_ids import repository
        from bsv_hq_live_sale import facts
        source,digest=active_source();current=facts(rows_for(source))
        with repository()._connection() as conn,conn.cursor() as cur:
            cur.execute("SELECT release_id::text,source_sha256,status,items FROM catalog.sale_release WHERE status IN ('ACTIVE','PENDING_PROJECTION')")
            records=cur.fetchall()
        active=next((r for r in records if r[2]=="ACTIVE"),None)
        pending=next((r for r in records if r[2]=="PENDING_PROJECTION"),None)
        old=active[3] if active else {}
        return {"raw_sha256":digest,"sale_release_id":active[0] if active else None,"sale_source_sha256":active[1].strip() if active else None,
                "pending_release_id":pending[0] if pending else None,
                "items":[{"id":k,"name":v["name"],"price_cents":v["price_cents"],"listed":k in old,"changed":k in old and old[k]!=v,
                          "approved_name":old[k].get("name") if k in old else None,
                          "approved_price_cents":old[k].get("price_cents") if k in old else None}
                         for k,v in current.items()]}

    @app.get("/api/v1/hq/catalog/versions", include_in_schema=False)
    def versions(request:Request):
        actor(request,"read")
        from bsv_hq_ids import repository
        with repository()._connection() as conn,conn.cursor() as cur:
            cur.execute("SELECT source_sha256,package_version,status,imported_at FROM audit.import_batch ORDER BY imported_at DESC LIMIT 100")
            return {"items":[{"sha256":r[0].strip(),"version":r[1],"status":r[2],"imported_at":r[3].isoformat()} for r in cur.fetchall()]}

    @app.get("/api/v1/hq/catalog/drafts", include_in_schema=False)
    def drafts(request: Request,record_id:str=""):
        # Queue visibility is not inherited from the general read-only grant.
        from domains.workforce.identity.core import DomainError
        try:
            entity,_ = actor(request,"draft")
        except DomainError as exc:
            if exc.status != 403:
                raise
            entity,_ = actor(request,"review")
        if record_id and not re.fullmatch(r"[CPMKRQT][0-9]{6}",record_id):fail("BAD_QUERY","商品编号无效。",422)
        return {"items":[x for x in list_drafts(private_root(),entity) if not x["kind"].startswith("knowledge_") and (not record_id or product_draft_matches(x,record_id))][:100]}

    @app.get("/api/v1/hq/catalog/requests/{request_id}", include_in_schema=False)
    def get_request_receipt(request: Request,request_id: str,expected_actor: str):
        entity,tr=actor(request,"draft")
        if expected_actor!=tr:fail("ACTOR_CHANGED","请使用原提交账号核对。",403)
        return request_receipt(private_root(),entity,tr,request_id)

    @app.post("/api/v1/hq/catalog/requests/{request_id}/abandon", include_in_schema=False)
    def abandon_request_receipt(request: Request,request_id: str,expected_actor: str):
        entity,tr=actor(request,"draft")
        if expected_actor!=tr:fail("ACTOR_CHANGED","请使用原提交账号核对。",403)
        return request_receipt(private_root(),entity,tr,request_id,abandon=True)

    @app.post("/api/v1/hq/catalog/drafts", include_in_schema=False)
    def create(request: Request, body: Draft):
        entity,tr = actor(request,"draft")
        if body.expected_actor is not None and body.expected_actor!=tr:fail("ACTOR_CHANGED","提交账号已切换，请恢复原账号。",403)
        if body.kind=="sale":
            require_sale_action(request,entity)
        root=private_root()
        def build():
            path,digest = active_source()
            rows=rows_for(path);check_draft(body,rows,digest)
            payload=body.model_dump(exclude_none=True,exclude={"expected_actor"})
            if body.kind=="sale":
                from bsv_hq_live_sale import facts
                current=facts(rows);payload["sale_facts"]={k:current[k] for k in body.fields}
            if body.kind=="create":
                from bsv_hq_ids import allocate
                try:payload["record_id"]=allocate(root,body.domain,tr,{row["id"] for group in rows.values() for row in group})[0]
                except ValueError:fail("ID_HISTORY_REQUIRED","永久ID历史尚未核验或号段耗尽。",409)
            return payload
        return create_idempotent_draft(root,entity,tr,body,build)

    @app.post("/api/v1/hq/catalog/drafts/{key}/review", include_in_schema=False)
    def review(request: Request, key: str, body: Review):
        entity,tr = actor(request,"review")
        root=private_root()
        if DRAFT_ID.fullmatch(key):
            f=root/(key+".json")
            if f.is_file() and not f.is_symlink():
                d=json.loads(f.read_text(encoding="utf-8"))
                if d.get("legal_entity")==entity and d.get("kind")=="sale":require_sale_action(request,entity)
        _,digest=active_source()
        return review_draft(root,key,entity,tr,body,digest)


    @app.post("/api/v1/hq/catalog/drafts/{key}/prepare", include_in_schema=False)
    def prepare_package(request: Request, key: str):
        entity,tr=actor(request,"review")
        if not DRAFT_ID.fullmatch(key):
            fail("NOT_FOUND","未找到草稿。",404)
        root=private_root()
        fd=os.open(root/".prepare.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"r+") as lock:
            # Refuse a concurrent converter rather than starting multiple workers.
            try:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                fail("PREPARE_BUSY","另一候选包正在生成，请查询草稿状态。",409)
            file=root/(key+".json")
            if file.is_symlink() or not file.is_file():
                fail("NOT_FOUND","未找到草稿。",404)
            data=json.loads(file.read_text(encoding="utf-8"))
            if data.get("legal_entity")!=entity:
                fail("NOT_FOUND","未找到草稿。",404)
            if data.get("reviewed_by")!=tr:
                fail("REVIEWER_REQUIRED","仅独立审核人可生成本候选包。",403)
            if data["status"]=="VERIFIED_PACKAGE_NOT_PUBLISHED":
                return data
            if data["status"]!="REVIEWED_NOT_PUBLISHED":
                fail("REVIEW_REQUIRED","草稿尚未独立审核。",409)
            path,digest=active_source()
            if data["baseline_sha256"]!=digest:
                fail("STALE_BASELINE","活动版本已变化，请重新审核。",409)
            from bsv_hq_candidate import prepare
            try:
                result=prepare(root,data,path)
            except (ValueError,OSError,KeyError,RuntimeError):
                fail("PACKAGE_PREPARE_BLOCKED","候选包未生成：需核对转换器、固定ID、公式、版本及数据契约。",409)
            data["package"]=result
            data["status"]=result["status"]
            data["prepared_by"]=tr
            data["prepared_at"]=now()
            save_json(file,data)
            return data


    @app.post("/api/v1/hq/catalog/drafts/{key}/release-request",include_in_schema=False)
    def release_request(request:Request,key:str):
        entity,tr=actor(request,"release")
        if not DRAFT_ID.fullmatch(key):fail("NOT_FOUND","未找到草稿。",404)
        root=private_root()
        fd=os.open(root/".prepare.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"r+") as lock:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:fail("PREPARE_BUSY","候选包处理中，请刷新。")
            file=root/(key+".json")
            if file.is_symlink() or not file.is_file():fail("NOT_FOUND","未找到草稿。",404)
            d=json.loads(file.read_text(encoding="utf-8"))
            if d.get("legal_entity")!=entity:fail("NOT_FOUND","未找到草稿。",404)
            if d.get("reviewed_by")!=tr or tr==d["created_by"]:fail("REVIEWER_REQUIRED","须由独立审核人申请发布。",403)
            if d.get("kind","").startswith("knowledge_"):fail("KNOWLEDGE_ROUTE_REQUIRED","请在制作知识审批中处理。",403)
            if d["status"]=="RELEASE_REQUESTED":return d
            if d["kind"]=="sale":require_sale_action(request,entity)
            expected="REVIEWED_NOT_PUBLISHED" if d["kind"] in {"rollback","sale"} else "VERIFIED_PACKAGE_NOT_PUBLISHED"
            if d["status"]!=expected:fail("PACKAGE_REQUIRED","请先审核并生成候选包。")
            _,digest=active_source()
            if digest!=d["baseline_sha256"]:fail("STALE_BASELINE","活动版本已变更。")
            if d["kind"]=="rollback":
                from bsv_hq_ids import repository
                with repository()._connection() as conn,conn.cursor() as cur:
                    cur.execute("SELECT status FROM audit.import_batch WHERE source_sha256=%s",(d["record_id"],))
                    row=cur.fetchone()
                    if not row or row[0]!="COMMITTED_RAW":fail("TARGET_NOT_IMPORTED","目标历史版本不存在。")
            d.update(status="RELEASE_REQUESTED",release_requested_by=tr,release_requested_at=now())
            save_json(file,d);return d
