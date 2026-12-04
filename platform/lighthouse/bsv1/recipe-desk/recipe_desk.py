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
    cur.execute("""SELECT product_id AS id,name_zh AS name,name_en AS en,category_l1 AS category FROM catalog.product WHERE _source_sha256=%s
    UNION ALL SELECT semifinished_id,name_zh,'' AS en,category_l1 FROM catalog.semifinished WHERE _source_sha256=%s ORDER BY id""",(source,source))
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
def latest(cur,ref):
    cur.execute("""SELECT revision_id,source_digest,instructions,published_at FROM catalog.recipe_desk_revision
        WHERE product_id=%s ORDER BY revision_id DESC LIMIT 1""",(ref,))
    return cur.fetchone()
def publish(cur,ref,source,expected_digest,expected_rev,body):
    if not body.strip() or len(body)>MAX_TEXT:raise ValueError("请输入完整、实际可执行的制作说明。")
    cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",("recipe-desk:"+ref,))
    row=recipe(cur,source,ref)
    if not row or row["digest"]!=expected_digest or current(cur)!=source:raise ValueError("原始配方已经变化，请重新加载。")
    old=latest(cur,ref)
    if str(old["revision_id"] if old else 0)!=expected_rev:raise ValueError("已有更新，请重新加载后再修改。")
    cur.execute("""INSERT INTO catalog.recipe_desk_revision(product_id,source_sha256,source_digest,instructions,published_by)
        VALUES (%s,%s,%s,%s,'recipe-admin') RETURNING revision_id""",(ref,source,expected_digest,body.strip()))
    return cur.fetchone()["revision_id"]
CSS="""*{box-sizing:border-box}body{margin:0;background:#f5f4f0;color:#202322;font:16px/1.6 system-ui,sans-serif}header{background:#182b28;color:white;padding:16px 20px}header a{color:white}main{max-width:850px;margin:auto;padding:16px}h1,h2{line-height:1.2}a{color:#205b4b}section,article,form.panel{background:white;border:1px solid #deded8;border-radius:12px;padding:16px;margin:12px 0}input,select,textarea,button{font:inherit;max-width:100%;padding:12px;border:1px solid #aaa;border-radius:8px}input,textarea,select{width:100%}textarea{min-height:320px}button{background:#205b4b;color:white;border:0;cursor:pointer}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;margin:0}small{color:#555}.warning{border-left:4px solid #ad6e20;padding:10px;background:#fff4dd}.good{color:#235b42}.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.row input{flex:1;min-width:140px}.item{display:block;text-decoration:none;font-size:18px;font-weight:600}.item small{font-weight:400}.sub{color:#5c645e}label{display:block;margin:10px 0}"""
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
    try:
        with conn() as c,c.cursor() as cur:
            if method=="GET":cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            source=current(cur)
            if method=="POST":
                if env.get("HTTP_ORIGIN")!=ORIGIN:return respond(start,"403 Forbidden")
                size=int(env.get("CONTENT_LENGTH") or 0)
                if not 0<size<=200000:return respond(start,"400 Bad Request")
                form=parse_qs(env["wsgi.input"].read(size).decode(),keep_blank_values=True)
                v=lambda k:form.get(k,[""])[0]
                if not hmac.compare_digest(v("csrf"),token()) or v("confirm")!="yes":return respond(start,"403 Forbidden")
                if v("source")!=source:return respond(start,"409 Conflict",page("请重新加载","<p>活动主库版本变化，请返回配方重新确认。</p>",True))
                publish(cur,v("id"),source,v("digest"),v("expected"),v("instructions"))
                c.commit()
                return respond(start,"303 See Other",headers=[("Location",link(True,v("id"),store))])
            if not ref:
                rows=get_catalog(cur,source)
                query=q.get("q",[""])[0][:100].casefold()
                matches=[x for x in rows if query in " ".join(str(x[k] or "") for k in ("id","name","en","category")).casefold()]
                options="".join("<option value='"+k+"'"+(" selected" if k==store else "")+">"+v+"</option>" for k,v in STORE_IDS.items())
                out="<h1>"+("制作标准维护" if admin else "查找酒品怎么做")+"</h1><form class='panel' method='get' action='"+root+"'><label>当前门店<select name='store'>"+options+"</select></label><div class='row'><input name='q' placeholder='搜索酒名、英文名或编号' value='"+E(query)+"'><button>搜索</button></div></form><p class='sub'>"+str(len(matches))+" / "+str(len(rows))+" 条现有成品及半成品 · "+STORE_IDS[store]+"</p>"
                for row in matches:
                    out+="<article><a class='item' href='"+E(link(admin,row["id"],store))+"'>"+E(row["name"] or row["id"])+"</a><small>"+E(" · ".join(str(row[k]) for k in ("id","en","category") if row[k]))+"</small></article>"
                return respond(start,"200 OK",page("制作知识",out,admin))
            row=recipe(cur,source,ref)
            if not row:return respond(start,"404 Not Found",page("商品不存在","<p>原主库没有该商品。</p>",admin))
            raw=source_text(row);rev=latest(cur,ref);fresh=bool(rev and rev["source_digest"]==row["digest"])
            title=row["name"] or ref
            out="<p><a href='"+root+"?"+urlencode({"store":store})+"'>← 返回酒品列表</a></p><h1>"+E(title)+"</h1><p class='sub'>"+E(ref)+" · "+STORE_IDS[store]+"</p>"
            if fresh:
                out+="<section><p class='good'>总部已发布营业制作说明 · V"+str(rev["revision_id"])+"</p><pre>"+E(rev["instructions"])+"</pre></section>"
            else:
                msg="主库已变更，旧营业说明须重新核对。" if rev else "以下为主库已有制作资料，尚未由总部在本入口确认。遇到不完整或冲突请联系负责人。"
                out+="<section><p class='warning'>"+msg+"</p><pre>"+E(raw or "原主库暂无制作资料，请联系负责人。")+"</pre></section>"
            if admin:
                old=rev["instructions"] if rev else raw
                fields={"id":ref,"source":source,"digest":row["digest"],"expected":str(rev["revision_id"] if rev else 0),"csrf":token()}
                out+="<form class='panel' method='post' action='"+E(link(True,ref,store))+"'><h2>在线修改并发布</h2>"+"".join("<input type='hidden' name='"+k+"' value='"+E(v)+"'>" for k,v in fields.items())+"<label>四店通用营业制作说明<textarea name='instructions' maxlength='24000' required>"+E(old)+"</textarea></label><label><input style='width:auto' type='checkbox' name='confirm' value='yes' required> 已核对实际原料、用量、做法和注意事项，确认发布给员工</label><button>保存并发布到四店</button></form><section><h2>原始主库资料（只读）</h2><pre>"+E(raw or "暂无原资料")+"</pre></section>"
            return respond(start,"200 OK",page(title,out,admin))
    except ValueError as e:
        return respond(start,"409 Conflict",page("请检查后重试","<p>"+E(str(e))+"</p><p><a href='"+E(link(admin,ref,store))+"'>返回并重新读取</a></p>",admin))
    except (psycopg.Error,RuntimeError):
        return respond(start,"503 Service Unavailable",page("暂不可用","<p>制作主库暂不可用，请联系总部。未替换为测试资料。</p>",admin))
class Server(ThreadingMixIn,WSGIServer):
    daemon_threads=True
class Quiet(WSGIRequestHandler):
    def log_message(self,*args):pass
if __name__=="__main__":
    with make_server("127.0.0.1",18769,app,server_class=Server,handler_class=Quiet) as server:
        server.serve_forever()
