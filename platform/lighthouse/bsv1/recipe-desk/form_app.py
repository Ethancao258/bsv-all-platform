"""Server-side form authentication around the existing recipe-desk business handlers.
Only this module accepts browser authentication. No employee master or stock ledger.
"""
import base64,contextvars,hashlib,hmac,html,json,os,re,secrets,sqlite3,threading,time
from contextlib import contextmanager
from http.cookies import SimpleCookie
from urllib.parse import parse_qs,urlencode,urlsplit
import recipe_desk as desk

PREFIX=desk.PREFIX
ORIGIN=desk.ORIGIN
COOKIE="__Secure-bsv_recipe_session"
PRE="__Secure-bsv_recipe_pre"
CURRENT=contextvars.ContextVar("recipe_session",default=None)
LIMIT=threading.BoundedSemaphore(4)
E=html.escape

def accounts():
    return json.loads(os.environ["BSV_RECIPE_FORM_ACCOUNTS"])
def fingerprint(info):
    return hashlib.sha256(json.dumps(info,sort_keys=True,separators=(",",":")).encode()).hexdigest()
def verify(name,pw,info):
    if len(pw)>128 or len(name)>40:return False
    try:
        actual=hashlib.scrypt(pw.encode(),salt=bytes.fromhex(info["salt"]),n=16384,r=8,p=1)
        return hmac.compare_digest(actual,bytes.fromhex(info["hash"]))
    except (ValueError,TypeError,KeyError):return False
def digest(s):return hashlib.sha256(s.encode()).hexdigest()
def database():
    path=os.environ.get("BSV_RECIPE_SESSION_DB","/var/lib/bsv-recipe-desk/sessions.sqlite3")
    db=sqlite3.connect(path,timeout=5)
    db.row_factory=sqlite3.Row
    return db
def init():
    with database() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS session (
            digest TEXT PRIMARY KEY, username TEXT NOT NULL, fingerprint TEXT NOT NULL,
            csrf TEXT NOT NULL, expires INTEGER NOT NULL)""")
        db.execute("CREATE TABLE IF NOT EXISTS failure (bucket TEXT PRIMARY KEY,n INTEGER NOT NULL,until INTEGER NOT NULL)")
def cookies(env):
    c=SimpleCookie()
    try:c.load(env.get("HTTP_COOKIE",""))
    except Exception:return {}
    return {k:v.value for k,v in c.items()}
def cookie(name,value,max_age=None):
    return name+"="+value+"; Path=/recipes/; Secure; HttpOnly; SameSite=Lax"+("; Max-Age="+str(max_age) if max_age is not None else "")
def active(raw):
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}",raw or ""):return None
    with database() as db:
        row=db.execute("SELECT * FROM session WHERE digest=? AND expires>?",(digest(raw),int(time.time()))).fetchone()
    if not row:return None
    result=dict(row)
    info=accounts().get(result["username"])
    if not info or not hmac.compare_digest(fingerprint(info),result["fingerprint"]):return None
    result["role"]=info["role"]
    return result
def revoke(raw):
    if raw:
        with database() as db:db.execute("DELETE FROM session WHERE digest=?",(digest(raw),))
def issue(name,remember,old):
    info=accounts()[name]
    ttl=8*3600 if info["role"]=="admin" else (14*86400 if remember else 12*3600)
    raw=secrets.token_urlsafe(32);csrf=secrets.token_urlsafe(32);now=int(time.time())
    with database() as db:
        db.execute("DELETE FROM session WHERE expires<=? OR digest=?",(now,digest(old or "")))
        db.execute("INSERT INTO session VALUES(?,?,?,?,?)",(digest(raw),name,fingerprint(info),csrf,now+ttl))
    return raw,ttl
def blocked(bucket):
    now=int(time.time())
    with database() as db:
        r=db.execute("SELECT n,until FROM failure WHERE bucket=?",(bucket,)).fetchone()
        return bool(r and r["until"]>now and r["n"]>=(30 if bucket=="global" else 8))
def fail(bucket):
    now=int(time.time())
    with database() as db:
        for key in ("global",bucket):
            db.execute("""INSERT INTO failure VALUES(?,1,?)
            ON CONFLICT(bucket) DO UPDATE SET n=CASE WHEN until<=? THEN 1 ELSE n+1 END,
            until=CASE WHEN until<=? THEN excluded.until ELSE until END""",(key,now+60,now,now))
def safe_next(value):
    if not value or len(value)>512:return PREFIX
    try:
        p=urlsplit(value)
        if p.scheme or p.netloc or p.fragment or p.path not in (PREFIX,PREFIX+"manage/"):return PREFIX
        q=parse_qs(p.query)
        out={k:v[0][:100] for k,v in q.items() if k in {"id","store","q","kind","status","history","draft","version"} and v}
        return p.path+("?"+urlencode(out) if out else "")
    except ValueError:return PREFIX
def respond(start,status,body="",headers=()):
    return desk.respond(start,status,body.encode() if isinstance(body,str) else body,headers)
def redirect(start,target,headers=()):
    return respond(start,"303 See Other",headers=[("Location",target),*headers])
def login_page(start,next_url,message="",status="200 OK"):
    pre=secrets.token_urlsafe(32)
    body="<h1>制作知识中心</h1><p>员工与管理人员使用公司发放的账号登录。</p>"
    if message:body+="<p class='warning'>"+E(message)+"</p>"
    body+="<form class='panel' method='post' action='/recipes/login'><input type='hidden' name='csrf' value='"+pre+"'><input type='hidden' name='next' value='"+E(safe_next(next_url))+"'><label>账号<input name='username' autocomplete='username' required maxlength='40' autofocus></label><label>密码<input name='password' type='password' autocomplete='current-password' required maxlength='128'></label><label><input type='checkbox' name='remember' value='1' style='width:auto'> 在此可信设备保持员工登录</label><button style='width:100%'>登录</button></form><small>公共设备使用后请退出；管理员会话最长8小时。</small>"
    return respond(start,status,desk.page("登录",body),[("Set-Cookie",cookie(PRE,pre,600))])
def form(env,max_size):
    try:
        size=int(env.get("CONTENT_LENGTH") or 0)
        if not 0<size<=max_size:return {}
        if not env.get("CONTENT_TYPE","").startswith("application/x-www-form-urlencoded"):return {}
        p=parse_qs(env["wsgi.input"].read(size).decode("utf-8"),keep_blank_values=True,max_num_fields=30)
        return {k:v[0] for k,v in p.items() if len(v)==1}
    except (ValueError,UnicodeError):return {}
def internal_auth(_header,mode):
    s=CURRENT.get()
    return bool(s and (mode=="read" or s["role"]=="admin"))
def internal_token():
    s=CURRENT.get()
    return s["csrf"] if s else ""
# Legacy business handlers are unchanged; replace their auth/CSRF adapters only.
desk.auth=internal_auth
desk.token=internal_token
original_page=desk.page
def page(title,body,admin=False):
    s=CURRENT.get()
    if s:
        managing=s["role"]=="admin" and admin
        admin_preview=s["role"]=="admin" and not admin
        mode="管理员模式" if managing else ("管理员账号 · 员工页面预览" if admin_preview else "员工模式 · 仅查询")
        menu="<section class='role-panel "+("role-admin" if s["role"]=="admin" else "role-staff")+"'><div class='row'><strong class='mode-label'>"+mode+"</strong><span class='role-name'>"+E(s["username"])+"</span><form method='post' action='/recipes/logout' class='role-logout'><input type='hidden' name='csrf' value='"+E(s["csrf"])+"'><button>退出</button></form></div>"
        if s["role"]=="admin":
            menu+="<p>"+("你正在管理公司四店共用制作资料。已发布的修改将供员工查询。" if managing else "此处为查询预览，不会修改产品。")+"</p><nav class='role-actions'><a href='/recipes/manage/'>制作管理</a><a href='/recipes/'>员工查询预览</a><a class='new-product' href='/hq/catalog'>＋ 新增产品</a></nav><p class='role-hint'>新增产品通过原总部商品中心分配永久编号、审核及发布；可能需要总部身份登录。正式资料生效后返回本页刷新，成品与半成品自动显示。新增不等于顾客酒单上架。</p>"
        else:
            menu+="<p>查看总部制作标准及本店物料位置。</p>"
        menu+="</section>"
        body=menu+body
    return original_page(title,body,admin)
desk.page=page
desk.CSS+="button,input,select{min-height:48px}a.item{min-height:44px;padding:10px 0}textarea{font-size:16px}a.tag{padding:8px 12px}.role-panel{padding:14px 16px;margin:8px 0 18px;border:1px solid #b8d0c1}.role-admin{background:#eaf3ed;border-left:5px solid #235b42}.role-staff{background:#f2f5f3}.mode-label{font-size:21px;color:#183e31}.role-name{font-size:14px;color:#52615a}.role-logout{margin-left:auto}.role-panel p{margin:8px 0}.role-actions{display:flex;flex-wrap:wrap;gap:8px}.role-actions a{min-height:48px;display:inline-flex;align-items:center;padding:9px 14px;border:1px solid #8ca69a;border-radius:8px;text-decoration:none;background:white}.role-actions .new-product{background:#205b4b;color:white;font-weight:700;border-color:#205b4b}.role-hint{font-size:14px;color:#43554b} @media(max-width:550px){main{padding:12px}.row{gap:8px}.row label{flex:1;min-width:140px}}"
def same_origin_post(env):
    # Explicit foreign/opaque origins never pass. If Origin is omitted, require
    # an exact HTTPS same-origin Referer; no suffix or forwarded-host matching.
    if env.get("HTTP_SEC_FETCH_SITE") in ("cross-site","same-site"):return False
    origin=env.get("HTTP_ORIGIN")
    if origin is not None and origin!="":return origin==ORIGIN
    try:
        ref=urlsplit(env.get("HTTP_REFERER",""))
        return ref.scheme=="https" and ref.netloc=="admin.bsvm.cn" and not ref.username and not ref.password
    except ValueError:return False

def source_error(start):
    return respond(start,"403 Forbidden",desk.page("请重新打开页面","<h1>页面来源校验未通过</h1><p>请从原网址重新打开页面后再操作。不要刷新旧的提交结果。</p><p><a href='/recipes/'>返回制作知识中心</a></p>"))

def app(env,start):
    # no-referrer can cause Chromium form POST Origin to be null. All HTML
    # responses, including the legacy editor, use same-origin instead.
    def send(status,headers,exc_info=None):
        headers=[(k,v) for k,v in headers if k.lower()!="referrer-policy"]
        headers.append(("Referrer-Policy","same-origin"))
        return start(status,headers) if exc_info is None else start(status,headers,exc_info)
    return handle(env,send)

def handle(env,start):
    path=env.get("PATH_INFO","");method=env.get("REQUEST_METHOD","GET")
    if path not in (PREFIX,PREFIX+"manage/",PREFIX+"login",PREFIX+"logout"):
        return respond(start,"404 Not Found")
    jar=cookies(env);raw=jar.get(COOKIE,"");session=active(raw)
    target=safe_next(path+"?"+env.get("QUERY_STRING",""))
    if path==PREFIX+"login":
        if method!="POST":return login_page(start,PREFIX)
        if not same_origin_post(env):return source_error(start)
        f=form(env,4096);name=f.get("username","").strip().lower();pw=f.get("password","");pre=jar.get(PRE,"")
        if not pre or not hmac.compare_digest(pre,f.get("csrf","")):return login_page(start,f.get("next",PREFIX),"登录页面已过期，请重试。","403 Forbidden")
        cfg=accounts();bucket=name if name in cfg else "unknown"
        if blocked("global") or blocked(bucket) or not LIMIT.acquire(blocking=False):
            return login_page(start,f.get("next",PREFIX),"登录尝试过多，请稍后重试。","429 Too Many Requests")
        try:
            info=cfg.get(name)
            dummy=next(iter(cfg.values()))
            ok=verify(name,pw,info or dummy) and info is not None
            if not ok:
                fail(bucket)
                return login_page(start,f.get("next",PREFIX),"账号或密码错误。","401 Unauthorized")
            remember=f.get("remember")=="1" and info["role"]=="read"
            new,ttl=issue(name,remember,raw)
            dest=safe_next(f.get("next",PREFIX))
            if info["role"]=="admin" and dest==PREFIX:dest=PREFIX+"manage/"
            if info["role"]!="admin" and dest.startswith(PREFIX+"manage/"):dest=PREFIX
            return redirect(start,dest,[("Set-Cookie",cookie(COOKIE,new,ttl if remember else None)),("Set-Cookie",cookie(PRE,"",0))])
        finally:LIMIT.release()
    if path==PREFIX+"logout":
        if method!="POST" or not session:return respond(start,"403 Forbidden")
        if not same_origin_post(env):return source_error(start)
        if not hmac.compare_digest(form(env,4096).get("csrf",""),session["csrf"]):return respond(start,"403 Forbidden")
        revoke(raw);return redirect(start,PREFIX,[("Set-Cookie",cookie(COOKIE,"",0))])
    if not session:
        if method!="GET":return respond(start,"401 Unauthorized","请先登录。")
        return login_page(start,target)
    if path==PREFIX+"manage/" and session["role"]!="admin":
        tok=CURRENT.set(session)
        try:return respond(start,"403 Forbidden",desk.page("没有管理权限","<h1>此账号仅能查询</h1><p><a href='/recipes/'>返回制作知识</a></p>"))
        finally:CURRENT.reset(tok)
    if method=="POST":
        if session["role"]!="admin":return respond(start,"403 Forbidden")
        if not same_origin_post(env):return source_error(start)
        # The legacy handler still checks exact Origin and session CSRF.
        # Only after same-origin validation, pass the canonical origin internally.
        env={**env,"HTTP_ORIGIN":ORIGIN}
    tok=CURRENT.set(session)
    try:
        # Ignore cached Basic credentials. Only server-side session may enter handler.
        params=parse_qs(env.get("QUERY_STRING",""),keep_blank_values=True)
        # Default to all C/P records, without hiding half-finished products.
        if not params.get("id") and "kind" not in params:params["kind"]=["all"]
        result=desk.app({**env,"HTTP_AUTHORIZATION":"","QUERY_STRING":urlencode(params,doseq=True),"BSV_RECIPE_ACTOR":"local:"+session["username"]},start)
        return result
    finally:CURRENT.reset(tok)
if __name__=="__main__":
    init()
    with desk.make_server("127.0.0.1",18769,app,server_class=desk.Server,handler_class=desk.Quiet) as server:
        server.serve_forever()
