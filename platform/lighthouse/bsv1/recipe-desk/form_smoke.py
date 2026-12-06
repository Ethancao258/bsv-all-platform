"""Real public HTTPS forms and cookie smoke. No production recipe write."""
import json,re,time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request,build_opener,HTTPCookieProcessor,HTTPRedirectHandler
from urllib.error import HTTPError,URLError
from http.cookiejar import CookieJar
from html import unescape
BASE="https://admin.bsvm.cn/recipes/"
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def client():return build_opener(HTTPCookieProcessor(CookieJar()),NoRedirect())
def req(c,path="",data=None,origin="https://admin.bsvm.cn",referer=None):
    raw=urlencode(data).encode() if data is not None else None
    headers={"Content-Type":"application/x-www-form-urlencoded","Sec-Fetch-Site":"same-origin"} if raw is not None else {}
    if raw is not None and origin is not None:headers["Origin"]=origin
    if referer:headers["Referer"]=referer
    try:
        with c.open(Request(BASE+path,data=raw,headers=headers),timeout=15) as r:return r.status,r.read().decode(),r.headers
    except HTTPError as e:return e.code,e.read().decode(),e.headers
def csrf(body):return unescape(re.search(r"name='csrf' value='([^']+)'",body).group(1))
def login(c,name,pw,remember=False):
    status,body,h=req(c)
    assert status==200 and "name='password'" in body and not h.get("WWW-Authenticate"),("FORM_REQUIRED",status)
    assert h.get_all("Referrer-Policy")==["same-origin"],("REFERRER_POLICY",h.get_all("Referrer-Policy"))
    data={"csrf":csrf(body),"username":name,"password":pw,"next":"/recipes/","remember":"1" if remember else ""}
    assert req(c,"login",data,origin="null",referer=BASE)[0]==403
    # Exercise both normal browser Origin and browser omission with same-origin Referer.
    status,body,h=req(c,"login",data,origin=None if remember else "https://admin.bsvm.cn",referer=BASE)
    assert status==303,("LOGIN_FAILED",name,status)
    cookie=next((x for x in h.get_all("Set-Cookie",[]) if x.startswith("__Secure-bsv_recipe_session=")),"")
    assert all(x in cookie for x in ("Secure","HttpOnly","SameSite=Lax","Path=/recipes/")),("COOKIE_FLAGS",name)
    if remember:assert "Max-Age=1209600" in cookie
    if name=="reviewer1":assert "Max-Age" not in cookie
    dest=h.get("Location")
    assert dest==("/recipes/manage/" if name=="reviewer1" else "/recipes/"),("LOGIN_REDIRECT",dest)
    status,body,_=req(c,dest.removeprefix("/recipes/"))
    assert status==200 and "退出" in body,("SESSION_FAILED",name,status)
    return body
for _ in range(12):
    try:
        status,body,h=req(client())
        if status==200 and "name='password'" in body:break
    except (URLError,TimeoutError):pass
    time.sleep(1)
staffpw=json.loads(Path("/etc/bsv-staff1-credentials.json").read_text())["password"]
adminpw=json.loads(Path("/etc/bsv-recipe-desk/form-admin.json").read_text())["password"]
staff=client();admin=client()
staff_home=login(staff,"staff1",staffpw,True)
admin_home=login(admin,"reviewer1",adminpw)
assert "员工模式 · 仅查询" in staff_home and "新增产品" not in staff_home
assert "管理员模式" in admin_home and "＋ 新增产品" in admin_home and "href='/hq/catalog'" in admin_home
print("ROLE_BANNER_AND_CANONICAL_CREATE_ENTRY_OK (HQ creation/publish not tested)")
assert req(staff,"manage/")[0]==403
assert req(staff,"manage/",{"csrf":"bad"})[0]==403
status,listing,_=req(staff,"?kind=all")
assert status==200
ids=list(dict.fromkeys(re.findall(r"id=([CP][0-9]{6})",listing)))
assert ids
for store in ("BSVM","BSVS","BSVT","BSVF"):
    st,detail,_=req(staff,"?"+urlencode({"id":ids[0],"store":store}))
    assert st==200 and ids[0] in detail,(store,st)
st,detail,_=req(admin,"manage/?"+urlencode({"id":ids[0]}))
assert st==200 and "保存并发布到四店" in detail and "保存草稿（不发布）" in detail
assert req(admin,"manage/?"+urlencode({"id":ids[0],"history":"1"}))[0]==200
assert req(staff,"manage/?"+urlencode({"id":ids[0],"history":"1"}))[0]==403
st,export,_=req(admin,"manage/?export=1")
assert st==200 and json.loads(export)["format"]=="BSV_RECIPE_INPUT_EXPORT_V1"
assert req(staff,"manage/?export=1")[0]==403
print("ADMIN_EXPORT_READ_OK; STAFF_EXPORT_DENIED")
print("DRAFT_EDITOR_HISTORY_ACCESS_OK (actual saves still pending)")
assert req(admin,"manage/",{"csrf":"invalid","confirm":"yes","source":"invalid"})[0]==403
st,body,_=req(staff)
assert req(staff,"logout",{"csrf":csrf(body)},origin=None,referer=BASE)[0]==303
assert req(staff,"manage/")[0]==200 and "name='password'" in req(staff,"manage/")[1]
print("FORM_HTTPS_STAFF1_REVIEWER1_FOUR_STORES_OK; STAFF_ADMIN_DENIED; CSRF_DENIED; LOGOUT_OK",len(ids))
print("Actual approved manager publish/readback remains required; no fake write.")
