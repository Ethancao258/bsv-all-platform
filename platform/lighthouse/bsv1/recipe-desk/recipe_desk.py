"""Limited operating recipe desk, on existing central PG catalog IDs.
This is a transitional operational instruction layer, not a master-data importer.
No identity, POS, pricing, payroll, customer menu, or existing release changes.
"""
import os, json, hashlib, hmac, base64, re, html
from decimal import Decimal
from urllib.parse import parse_qs, urlencode
from wsgiref.simple_server import make_server, WSGIRequestHandler
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

PREFIX="/recipes/"
ORIGIN="https://admin.bsvm.cn"
STORE_IDS={"BSVM":"密云","BSVS":"顺义","BSVT":"通州","BSVF":"富民街"}
MAX_TEXT=24000
E=html.escape

def sha(v):
    return hashlib.sha256(json.dumps(v,ensure_ascii=False,sort_keys=True,default=str,separators=(",",":")).encode()).hexdigest()
def conn():
    return psycopg.connect(os.environ["BSV_RECIPE_DSN"],row_factory=dict_row,connect_timeout=4)
def account(name,password):
    salt=os.urandom(16)
    digest=hashlib.scrypt(password.encode(),salt=salt,n=16384,r=8,p=1)
    return {"username":name,"salt":salt.hex(),"hash":digest.hex()}
def auth(header,mode):
    cfg=json.loads(os.environ["BSV_RECIPE_ACCOUNTS"])
    info=cfg[mode]
    try:
        scheme,raw=header.split(" ",1)
        if scheme.lower()!="basic" or len(raw)>512:return False
        user,password=base64.b64decode(raw,validate=True).decode().split(":",1)
        if len(password)>128:return False
        actual=hashlib.scrypt(password.encode(),salt=bytes.fromhex(info["salt"]),n=16384,r=8,p=1)
        return hmac.compare_digest(user,info["username"]) and hmac.compare_digest(actual,bytes.fromhex(info["hash"]))
    except (ValueError,UnicodeError,TypeError):return False
def token():
    return hmac.new(os.environ["BSV_RECIPE_CSRF"].encode(),b"recipe-admin-publish",hashlib.sha256).hexdigest()
def current(cur):
    cur.execute("SELECT source_sha256 FROM catalog.active_content WHERE singleton_id=1")
    row=cur.fetchone()
    if not row:raise RuntimeError("no active source")
    return row["source_sha256"].strip()
def get_catalog(cur,source):
    cur.execute("""SELECT x.*,v.revision_id,v.source_sha256 AS published_source FROM (
    SELECT product_id AS id,name_zh AS name,name_en AS en,category_l1 AS category FROM catalog.product WHERE _source_sha256=%s
    UNION ALL SELECT semifinished_id,name_zh,'' AS en,category_l1 FROM catalog.semifinished WHERE _source_sha256=%s
    ) x LEFT JOIN LATERAL (SELECT revision_id,source_sha256 FROM catalog.recipe_desk_revision WHERE product_id=x.id ORDER BY revision_id DESC LIMIT 1) v ON true ORDER BY x.id""",(source,source))
    return cur.fetchall()
def recipe(cur,source,ref):
    if not re.fullmatch(r"[CP]\d{6}",ref):return None
    if ref.startswith("C"):
        cur.execute("""SELECT product_id AS id,name_zh AS name,name_en AS en,recipe_text,prep_steps_full,glassware,method,
        prep_note_extra AS notes,allergen,locator_guide AS locator,content_review_status FROM catalog.product
        WHERE product_id=%s AND _source_sha256=%s""",(ref,source))
        col="output_product_id"
    else:
        cur.execute("""SELECT semifinished_id AS id,name_zh AS name,'' AS en,recipe_text,prep_steps_full,
        '' AS glassware,method,operation_note AS notes,'' AS allergen,material_locator AS locator,content_review_status,
        shelf_life,storage_condition FROM catalog.semifinished WHERE semifinished_id=%s AND _source_sha256=%s""",(ref,source))
        col="output_semifinished_id"
    row=cur.fetchone()
    if not row:return None
    cur.execute("""SELECT r.recipe_step_id,r.input_material_id,m.name_zh AS material,r.input_qty,r.input_unit,
        r.recipe_text_step,r.prep_steps_full_step,r.output_note_extra,r.prep_duration_sec,r.locator_guide_step
        FROM catalog.recipe_step r LEFT JOIN catalog.material m ON m.material_id=r.input_material_id AND m._source_sha256=r._source_sha256
        WHERE r."""+col+"=%s AND r._source_sha256=%s ORDER BY r._excel_row",(ref,source))
    rows=cur.fetchall()
    row["rows"]=rows
    row["digest"]=sha(row)
    # Do not change the legacy digest merely to enrich display.
    for item in rows:
        linked=item.get("input_material_id") or ""
        if not item.get("material") and re.fullmatch(r"P\d{6}",linked):
            cur.execute("SELECT name_zh FROM catalog.semifinished WHERE semifinished_id=%s AND _source_sha256=%s",(linked,source))
            name=cur.fetchone()
            if name:item["material"]=name["name_zh"]
    return row
def source_text(row):
    blocks=[]
    def field(label,value):
        if value is not None and str(value).strip():blocks.append(label+"："+str(value))
    field("原配方",row["recipe_text"])
    for r in row["rows"]:
        parts=[str(x) for x in (r["material"] or r["input_material_id"],r["input_qty"],r["input_unit"]) if x is not None and str(x).strip()]
        field("物料", " ".join(parts))
        field("原步骤",r["recipe_text_step"]);field("制作步骤",r["prep_steps_full_step"])
        field("补充",r["output_note_extra"]);field("时间（秒）",r["prep_duration_sec"])
    field("制作方法",row["method"]);field("完整步骤",row["prep_steps_full"]);field("杯具",row["glassware"])
    field("注意事项",row["notes"]);field("过敏原",row["allergen"])
    field("效期",row.get("shelf_life"));field("储存",row.get("storage_condition"))
    return "\n\n".join(blocks)

def source_location(row):
    parts=[]
    if row.get("locator"):parts.append(str(row["locator"]))
    for r in row.get("rows",[]):
        if r.get("locator_guide_step"):
            parts.append(str(r.get("material") or r.get("input_material_id") or "物料")+"："+str(r["locator_guide_step"]))
    return "\n".join(dict.fromkeys(parts))

def usable_source(row):
    return bool(str(row.get("recipe_text") or "").strip() or str(row.get("prep_steps_full") or "").strip() or any(r.get("recipe_text_step") or r.get("prep_steps_full_step") or (r.get("input_material_id") and r.get("input_qty") is not None) for r in row.get("rows",[])))

def latest(cur,ref):
    cur.execute("""SELECT revision_id,source_digest,instructions,published_at,store_notes FROM catalog.recipe_desk_revision
        WHERE product_id=%s ORDER BY revision_id DESC LIMIT 1""",(ref,))
    return cur.fetchone()
def save_snapshot(cur,ref,source,digest,expected,body,notes,actor):
    if not re.fullmatch(r"[CP]\d{6}",ref) or not re.fullmatch(r"[0-9a-f]{64}",source) or not re.fullmatch(r"[0-9a-f]{64}",digest) or not re.fullmatch(r"\d{1,18}",expected):
        raise ValueError("保存基准无效，请重新打开产品。")
    if len(body)>MAX_TEXT or any(k not in STORE_IDS or len(v)>4000 for k,v in notes.items()):
        raise ValueError("制作说明或位置超过长度限制。")
    if actor not in ("local:reviewer1","local:recipe-admin"):raise ValueError("管理会话无效。")
    cur.execute("""INSERT INTO catalog.recipe_desk_draft_snapshot(product_id,source_sha256,source_digest,base_revision,instructions,store_notes,actor)
        VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING draft_id""",(ref,source,digest,int(expected),body,Jsonb(notes),actor))
    return cur.fetchone()["draft_id"]

def versions(cur,ref):
    cur.execute("""SELECT revision_id,published_at,source_digest,instructions,store_notes,published_by
        FROM catalog.recipe_desk_revision WHERE product_id=%s ORDER BY revision_id DESC""",(ref,))
    return cur.fetchall()

def drafts(cur,ref):
    cur.execute("""SELECT draft_id,saved_at,base_revision,source_digest,instructions,store_notes,actor
        FROM catalog.recipe_desk_draft_snapshot WHERE product_id=%s ORDER BY draft_id DESC""",(ref,))
    return cur.fetchall()

def publish(cur,ref,source,expected_digest,expected_rev,body,store_notes=None):
    if not body.strip() or len(body)>MAX_TEXT:raise ValueError("请输入完整、实际可执行的制作说明。")
    store_notes=store_notes or {}
    if not isinstance(store_notes,dict) or any(k not in STORE_IDS or not isinstance(v,str) or len(v)>4000 for k,v in store_notes.items()):raise ValueError("门店位置说明无效。")
    store_notes={k:v.strip() for k,v in store_notes.items() if v.strip()}
    cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",("recipe-desk:"+ref,))
    row=recipe(cur,source,ref)
    if not row or row["digest"]!=expected_digest or current(cur)!=source:raise ValueError("原始配方已经变化，请重新加载。")
    old=latest(cur,ref)
    if str(old["revision_id"] if old else 0)!=expected_rev:raise ValueError("已有更新，请重新加载后再修改。")
    cur.execute("""INSERT INTO catalog.recipe_desk_revision(product_id,source_sha256,source_digest,instructions,published_by,store_notes)
        VALUES (%s,%s,%s,%s,'recipe-admin',%s) RETURNING revision_id""",(ref,source,expected_digest,body.strip(),Jsonb(store_notes)))
    return cur.fetchone()["revision_id"]
CSS="""*{box-sizing:border-box}body{margin:0;background:#f5f4f0;color:#202322;font:16px/1.6 system-ui,sans-serif}header{background:#182b28;color:white;padding:16px 20px}header a{color:white}main{max-width:850px;margin:auto;padding:16px}h1,h2{line-height:1.2}a{color:#205b4b}section,article,form.panel{background:white;border:1px solid #deded8;border-radius:12px;padding:16px;margin:12px 0}input,select,textarea,button{font:inherit;max-width:100%;padding:12px;border:1px solid #aaa;border-radius:8px}input,textarea,select{width:100%}textarea{min-height:320px}button{background:#205b4b;color:white;border:0;cursor:pointer}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;margin:0}small{color:#555}.warning{border-left:4px solid #ad6e20;padding:10px;background:#fff4dd}.good{color:#235b42}.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.row input{flex:1;min-width:140px}.item{display:block;text-decoration:none;font-size:18px;font-weight:600}.item small{font-weight:400}.sub{color:#5c645e}label{display:block;margin:10px 0}"""
CSS+=".tag{display:inline-block;padding:2px 8px;background:#eef0ea;border-radius:5px;font-size:13px}.good{font-weight:600}.location{background:#f0f7f2}textarea.short{min-height:90px}.item{padding:5px 0}.statusline{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.notice{border:1px solid #609a79;background:#edf7ef;padding:12px;border-radius:8px}.product-list article{margin:7px 0;padding:10px 14px}details>summary{cursor:pointer;font-weight:600}"
def page(title,body,admin=False):
    root=PREFIX+("manage/" if admin else "")
    return ("<!doctype html><html lang='zh-CN'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>"+E(title)+" · BSV</title><style>"+CSS+"</style><header><b>BAR ST. VINCENT</b> · <a href='"+root+"'>"+("总部制作管理" if admin else "员工制作知识")+"</a></header><main>"+body+"</main></html>").encode()
def respond(start,status,body=b"",headers=()):
    start(status,[("Content-Type","text/html; charset=utf-8"),("Content-Length",str(len(body))),("Cache-Control","no-store"),("X-Content-Type-Options","nosniff"),("Referrer-Policy","no-referrer"),("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")]+list(headers))
    return [body]
def link(admin,ref,store):
    return PREFIX+("manage/" if admin else "")+"?"+urlencode({"id":ref,"store":store})
def app(env,start):
    path=env.get("PATH_INFO",""); method=env.get("REQUEST_METHOD","GET")
    admin=path==PREFIX+"manage/"
    if path not in (PREFIX,PREFIX+"manage/"):return respond(start,"404 Not Found")
    if not auth(env.get("HTTP_AUTHORIZATION",""),"admin" if admin else "read"):
        return respond(start,"401 Unauthorized",page("登录","<p>请输入总部发放的"+("编辑" if admin else "查询")+"账号和密码。</p>",admin),[("WWW-Authenticate",'Basic realm="BSV Recipe '+("Admin" if admin else "Staff")+'", charset="UTF-8"')])
    if method not in (("GET","POST") if admin else ("GET",)):return respond(start,"405 Method Not Allowed")
    q=parse_qs(env.get("QUERY_STRING",""),keep_blank_values=True)
    ref=q.get("id",[""])[0];store=q.get("store",["BSVM"])[0]
    if store not in STORE_IDS:store="BSVM"
    root=PREFIX+("manage/" if admin else "")
    snapshot_id=None
    try:
        with conn() as c,c.cursor() as cur:
            if method=="GET":cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            source=current(cur)
            if admin and method=="GET" and q.get("export",[""])[0]=="1":
                # Export every saved record, including products removed from the active catalog.
                result={"format":"BSV_RECIPE_INPUT_EXPORT_V1","active_source":source}
                for table,key in (("recipe_desk_revision","revision_id"),("recipe_desk_draft_snapshot","draft_id")):
                    cur.execute("SELECT to_jsonb(t) AS record FROM catalog."+table+" t ORDER BY "+key)
                    result[table]=[x["record"] for x in cur.fetchall()]
                payload=json.dumps(result,ensure_ascii=False,default=str,indent=2).encode("utf-8")
                start("200 OK",[("Content-Type","application/json; charset=utf-8"),("Content-Length",str(len(payload))),("Content-Disposition",'attachment; filename="bsv-recipe-inputs.json"'),("Cache-Control","no-store"),("X-Content-Type-Options","nosniff")])
                return [payload]
            if method=="POST":
                if env.get("HTTP_ORIGIN")!=ORIGIN:return respond(start,"403 Forbidden")
                size=int(env.get("CONTENT_LENGTH") or 0)
                if not 0<size<=200000:return respond(start,"400 Bad Request")
                form=parse_qs(env["wsgi.input"].read(size).decode(),keep_blank_values=True)
                v=lambda k:form.get(k,[""])[0]
                if not hmac.compare_digest(v("csrf"),token()):return respond(start,"403 Forbidden")
                if v("action") not in ("draft","publish",""):return respond(start,"400 Bad Request")
                if v("action")!="draft" and v("confirm")!="yes":return respond(start,"403 Forbidden")
                ref=v("id")
                notes={k:v("location_"+k) for k in STORE_IDS}
                # Preserve the submitted input in a committed snapshot before trying publication.
                pending_snapshot=save_snapshot(cur,ref,v("source"),v("digest"),v("expected"),v("instructions"),notes,env.get("BSV_RECIPE_ACTOR",""))
                c.commit()
                snapshot_id=pending_snapshot
                if v("action")=="draft":
                    return respond(start,"303 See Other",headers=[("Location",link(True,ref,store)+"&draft="+str(snapshot_id)+"&draft_saved=1")])
                if v("source")!=current(cur):raise ValueError("活动主库版本变化，请核对后重新发布。")
                revision=publish(cur,ref,source,v("digest"),v("expected"),v("instructions"),notes)
                c.commit()
                return respond(start,"303 See Other",headers=[("Location",link(True,v("id"),store)+"&saved="+str(revision))])
            if not ref:
                rows=get_catalog(cur,source)
                query=q.get("q",[""])[0][:100].casefold()
                kind=q.get("kind",["C"])[0]
                if kind not in ("C","P","all"):kind="C"
                if query and "kind" not in q:kind="all"
                status=q.get("status",["all"])[0]
                def state(x):
                    if not x.get("revision_id"):return "pending"
                    return "saved" if str(x.get("published_source") or "").strip()==source else "changed"
                labels={"pending":"待确认","saved":"已有发布记录","changed":"原主库更新·请核对"}
                matches=[x for x in rows if (kind=="all" or x["id"].startswith(kind)) and (status=="all" or state(x)==status) and query in " ".join(str(x[k] or "") for k in ("id","name","en","category")).casefold()]
                def opts(values,selected):return "".join("<option value='"+E(k)+"'"+(" selected" if k==selected else "")+">"+E(v)+"</option>" for k,v in values.items())
                out="<h1>"+("制作标准维护" if admin else "查找酒品怎么做")+"</h1><form class='panel' method='get' action='"+root+"'><label>当前门店<select name='store'>"+opts(STORE_IDS,store)+"</select></label><div class='row'><input name='q' placeholder='搜索酒名、英文名或编号' value='"+E(query)+"'><button>搜索</button></div><div class='row'><label>产品类别<select name='kind'>"+opts({"C":"成品酒水","P":"半成品 / 预调原料","all":"全部资料"},kind)+"</select></label><label>发布状态<select name='status'>"+opts({"all":"全部",**labels},status)+"</select></label></div></form><p class='sub'>"+str(len(matches))+" / "+str(len(rows))+" 条现有成品及半成品 · "+STORE_IDS[store]+"</p>"
                out+="<p class='sub'>"+("先维护今晚销售的成品。保存后四店刷新即可读取；位置说明按门店显示。" if admin else "选择所在门店，搜索酒品，优先阅读总部发布版本。待确认资料请与负责人核对。")+"</p>"
                if admin:out+="<p><a href='/recipes/manage/?export=1'>导出全部人工录入及历史草稿（JSON）</a></p>"
                out+="<div class='product-list'>"
                for row in matches:
                    s=state(row)
                    out+="<article><a class='item' href='"+E(link(admin,row["id"],store))+"'>"+E(row["name"] or row["id"])+"</a><div class='statusline'><span class='tag'>"+labels[s]+"</span><small>"+E(" · ".join(str(row[k]) for k in ("id","en","category") if row[k]))+"</small></div></article>"
                if not matches:out+="<section>没有找到符合条件的产品。请调整筛选或搜索。</section>"
                return respond(start,"200 OK",page("制作知识",out+"</div>",admin))
            row=recipe(cur,source,ref)
            if not row:return respond(start,"404 Not Found",page("商品不存在","<p>原主库没有该商品。</p>",admin))
            raw=source_text(row);rev=latest(cur,ref);fresh=bool(rev and rev["source_digest"]==row["digest"])
            title=row["name"] or ref
            out="<p><a href='"+root+"?"+urlencode({"store":store,"kind":"all"})+"'>← 返回酒品列表</a></p><h1>"+E(title)+"</h1><p class='sub'>"+E(ref)+" · "+STORE_IDS[store]+"</p>"
            out+="<div class='statusline'>"+ "".join("<a class='tag' href='"+E(link(admin,ref,k))+"'>"+E(v)+("</a>" if k!=store else " ✓</a>") for k,v in STORE_IDS.items())+"</div>"
            saved=q.get("saved",[""])[0]
            if admin and fresh and saved==str(rev["revision_id"]):out+="<p class='notice'>已写入服务器中央数据库 · V"+E(saved)+"。四店员工刷新即可读取。</p>"
            if fresh:
                out+="<section><p class='good'>总部已发布营业制作说明 · V"+str(rev["revision_id"])+"</p><pre>"+E(rev["instructions"])+"</pre></section>"
            else:
                msg="主库已变更，旧营业说明须重新核对。" if rev else "以下为主库已有制作资料，尚未由总部在本入口确认。遇到不完整或冲突请联系负责人。"
                if not usable_source(row):msg+=" 原资料缺少可执行制作内容，不要凭空制作。"
                out+="<section><p class='warning'>"+msg+"</p><pre>"+E(raw or "原主库暂无制作资料，请联系负责人。")+"</pre></section>"
            old_notes=(rev or {}).get("store_notes") or {}
            loc=source_location(row)
            selected=old_notes.get(store,"") if fresh else ""
            if rev and not fresh:
                out+="<section><p class='warning'>上次人工录入 V"+str(rev["revision_id"])+" · 待重新确认，仅供核对，不作为当前出品标准</p><details><summary>查看保留的历史制作内容</summary><pre>"+E(rev["instructions"])+"</pre></details></section>"
                if old_notes.get(store):
                    out+="<section><p class='warning'>上次本店位置 · 待重新确认</p><pre>"+E(old_notes[store])+"</pre></section>"
            out+="<section class='location'><h2>"+STORE_IDS[store]+" · 去哪里找东西</h2><pre>"+E(selected or "本店位置尚未由总部确认，请向当班负责人核对。")+"</pre>"
            if loc:out+="<details><summary>原主库物料查找提示（非本店确认）</summary><pre>"+E(loc)+"</pre></details>"
            out+="</section>"
            if admin:
                old=rev["instructions"] if rev else raw
                edit_notes=old_notes
                if q.get("history",[""])[0]=="1":
                    out+="<section><h2>历史版本与草稿</h2><p>加载旧资料不会修改员工页面；须核对后另行发布新版本。</p>"
                    for d in drafts(cur,ref):
                        out+="<p><a href='"+E(link(True,ref,store)+"&draft="+str(d["draft_id"]))+"'>草稿 #"+str(d["draft_id"])+"</a> · "+E(str(d["saved_at"]))+" · "+E(d["actor"])+"</p>"
                    for v in versions(cur,ref):
                        out+="<p><a href='"+E(link(True,ref,store)+"&version="+str(v["revision_id"]))+"'>正式历史 V"+str(v["revision_id"])+"</a> · "+E(str(v["published_at"]))+"</p>"
                    out+="</section>"
                out+="<p><a href='"+E(link(True,ref,store)+"&history=1")+"'>查看历史版本与已保存草稿</a></p>"
                draft_ref=q.get("draft",[""])[0]; version_ref=q.get("version",[""])[0]
                if draft_ref or version_ref:
                    chosen=next((x for x in (drafts(cur,ref) if draft_ref else versions(cur,ref)) if str(x["draft_id"] if draft_ref else x["revision_id"])==(draft_ref or version_ref)),None)
                    if not chosen:return respond(start,"404 Not Found",page("资料不存在","<p>未找到该商品的指定版本。</p>",True))
                    old=chosen["instructions"];edit_notes=chosen["store_notes"] or {}
                    out+="<section><p class='warning'>"+("草稿已保存至中央数据库；尚未发布。" if draft_ref and q.get("draft_saved",[""])[0]=="1" else "已加载历史资料；尚未发布。")+" 请对照上方现行标准与原主库，核对后再发布，不会自动覆盖其他管理者的更新。</p></section>"
                fields={"id":ref,"source":source,"digest":row["digest"],"expected":str(rev["revision_id"] if rev else 0),"csrf":token()}
                out+="<form class='panel' method='post' action='"+E(link(True,ref,store))+"'><h2>在线修改并发布</h2>"+"".join("<input type='hidden' name='"+k+"' value='"+E(v)+"'>" for k,v in fields.items())+"<label>四店通用营业制作说明<textarea name='instructions' maxlength='24000'>"+E(old)+"</textarea></label><h2>各门店物料位置</h2><p class='sub'>按实际店内货架、冰箱、吧台位置填写；不知道就留空，不要猜测。切换门店前先保存。</p>"
                for k,v in STORE_IDS.items():
                    out+="<label>"+v+"<textarea class='short' name='location_"+k+"' maxlength='4000' placeholder='例如：物料名称、柜位或冰箱层（填写真实位置）'>"+E(edit_notes.get(k,""))+"</textarea></label>"
                out+="<label><input style='width:auto' type='checkbox' name='confirm' value='yes'> 已核对实际原料、用量、做法、注意事项及填写的位置，确认发布给员工</label><div class='row'><button name='action' value='draft' style='background:#52645b'>保存草稿（不发布）</button><button name='action' value='publish'>保存并发布到四店</button></div><p class='sub'>录入过程中请及时保存草稿，刷新或关闭前先保存。未提交内容不会自动保存。</p></form><section><h2>原始主库资料（只读）</h2><pre>"+E(raw or "暂无原资料")+"</pre></section>"
                if fresh:out+="<p><a href='"+E(link(False,ref,store))+"'>打开员工实际查看页面</a></p>"
            return respond(start,"200 OK",page(title,out,admin))
    except ValueError as e:
        recover=link(admin,ref,store)+("&draft="+str(snapshot_id) if snapshot_id is not None else "")
        return respond(start,"409 Conflict",page("请检查后重试","<p>"+E(str(e))+"</p><p>"+("本次输入已保存在中央数据库草稿中，未覆盖现有版本。" if snapshot_id is not None else "本次输入未确认保存，请返回原页面检查。")+"</p><p><a href='"+E(recover)+"'>"+("恢复本次输入并核对最新版" if snapshot_id is not None else "返回并重新读取")+"</a></p>",admin))
    except (psycopg.Error,RuntimeError):
        recovery=("<p><a href='"+E(link(True,ref,store)+"&draft="+str(snapshot_id))+"'>恢复已保存的本次输入</a></p>") if admin and snapshot_id is not None else "<p>本次提交未确认保存，请勿关闭原编辑页面。</p>"
        return respond(start,"503 Service Unavailable",page("暂不可用","<p>制作主库暂不可用，请联系总部。未替换为测试资料。</p>"+recovery,admin))
class Server(ThreadingMixIn,WSGIServer):
    daemon_threads=True
class Quiet(WSGIRequestHandler):
    def log_message(self,*args):pass
if __name__=="__main__":
    with make_server("127.0.0.1",18769,app,server_class=Server,handler_class=Quiet) as server:
        server.serve_forever()
