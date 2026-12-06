import os,unittest,tempfile,json,io
from urllib.parse import urlencode
import recipe_desk as d
import form_app as f
class Test(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        os.environ["BSV_RECIPE_SESSION_DB"]=self.tmp.name+"/sessions.sqlite"
        os.environ["BSV_RECIPE_FORM_ACCOUNTS"]=json.dumps({"staff1":{**d.account("staff1","staff-secret"),"role":"read"},"reviewer1":{**d.account("reviewer1","admin-secret"),"role":"admin"}})
        f.init()
    def tearDown(self):self.tmp.cleanup()
    def request(self,path="/recipes/",method="GET",data=None,cookie="",origin=f.ORIGIN,referer="",site="same-origin"):
        out=[];raw=urlencode(data or {}).encode()
        env={"PATH_INFO":path,"REQUEST_METHOD":method,"QUERY_STRING":"","HTTP_COOKIE":cookie,"HTTP_ORIGIN":origin,"HTTP_REFERER":referer,"HTTP_SEC_FETCH_SITE":site,"CONTENT_LENGTH":str(len(raw)),"CONTENT_TYPE":"application/x-www-form-urlencoded","wsgi.input":io.BytesIO(raw)}
        body=b"".join(f.app(env,lambda s,h:out.append((s,h)))).decode()
        return out[0][0],dict(out[0][1]),body
    def test_no_challenge(self):
        status,h,body=self.request()
        self.assertEqual(status,"200 OK");self.assertNotIn("WWW-Authenticate",h);self.assertIn("name='password'",body);self.assertEqual(h["Referrer-Policy"],"same-origin")
    def test_scope_revoke(self):
        raw,_=f.issue("staff1",True,"")
        self.assertEqual(self.request("/recipes/manage/",cookie=f.COOKIE+"="+raw)[0],"403 Forbidden")
        self.assertEqual(self.request("/recipes/manage/","POST",{},f.COOKIE+"="+raw)[0],"403 Forbidden")
        f.revoke(raw);self.assertIsNone(f.active(raw))
    def test_role_and_credential_change(self):
        raw,_=f.issue("reviewer1",False,"")
        self.assertEqual(f.active(raw)["role"],"admin")
        cfg=f.accounts();cfg["reviewer1"]={**d.account("reviewer1","new-secret"),"role":"admin"}
        os.environ["BSV_RECIPE_FORM_ACCOUNTS"]=json.dumps(cfg)
        self.assertIsNone(f.active(raw))
    def test_login_csrf_and_redirect(self):
        self.assertEqual(f.safe_next("https://bad.invalid/"),"/recipes/")
        self.assertEqual(f.safe_next("//bad.invalid/"),"/recipes/")
        self.assertEqual(self.request("/recipes/login","POST",{"username":"reviewer1","password":"admin-secret"},origin="https://bad.invalid")[0],"403 Forbidden")
        self.assertEqual(self.request("/recipes/login","POST",{"username":"reviewer1","password":"admin-secret"})[0],"403 Forbidden")
    def test_form_login_cookie_persistent_and_expiry(self):
        status,h,_=self.request()
        pre=h["Set-Cookie"].split(";",1)[0]
        token=pre.split("=",1)[1]
        status,h,body=self.request("/recipes/login","POST",{"csrf":token,"username":"staff1","password":"staff-secret","remember":"1","next":"/recipes/manage/"},pre)
        self.assertEqual(status,"303 See Other")
        self.assertEqual(h["Location"],"/recipes/")
        # Multiple Set-Cookie values must be checked from the raw headers; issue directly for storage test.
        raw,ttl=f.issue("staff1",True,"")
        header=f.cookie(f.COOKIE,raw,ttl)
        for flag in ("Secure","HttpOnly","SameSite=Lax","Path=/recipes/","Max-Age=1209600"):
            self.assertIn(flag,header)
        f.init()
        self.assertEqual(f.active(raw)["username"],"staff1")
        with f.database() as db:db.execute("UPDATE session SET expires=0")
        self.assertIsNone(f.active(raw))
    def test_browser_source_policy(self):
        valid={"HTTP_ORIGIN":f.ORIGIN,"HTTP_SEC_FETCH_SITE":"same-origin"}
        self.assertTrue(f.same_origin_post(valid))
        self.assertTrue(f.same_origin_post({"HTTP_REFERER":f.ORIGIN+"/recipes/"}))
        for bad in ({"HTTP_ORIGIN":"null","HTTP_REFERER":f.ORIGIN+"/recipes/"},
                    {"HTTP_ORIGIN":"https://evil.invalid","HTTP_REFERER":f.ORIGIN+"/recipes/"},
                    {"HTTP_REFERER":"https://admin.bsvm.cn.evil.invalid/recipes/"},
                    {"HTTP_REFERER":"http://admin.bsvm.cn/recipes/"},
                    {"HTTP_ORIGIN":f.ORIGIN,"HTTP_SEC_FETCH_SITE":"cross-site"},{}):
            self.assertFalse(f.same_origin_post(bad))
        _,h,_=self.request()
        pre=h["Set-Cookie"].split(";",1)[0]
        token=pre.split("=",1)[1]
        data={"csrf":token,"username":"staff1","password":"staff-secret"}
        self.assertEqual(self.request("/recipes/login","POST",data,pre,origin="null",referer=f.ORIGIN+"/recipes/")[0],"403 Forbidden")
        self.assertEqual(self.request("/recipes/login","POST",data,pre,origin="",referer=f.ORIGIN+"/recipes/")[0],"303 See Other")
        raw,_=f.issue("staff1",False,"")
        s=f.active(raw)
        self.assertEqual(self.request("/recipes/logout","POST",{"csrf":s["csrf"]},f.COOKIE+"="+raw,origin="",referer=f.ORIGIN+"/recipes/")[0],"303 See Other")
    def test_admin_source_guard(self):
        from unittest.mock import patch
        raw,_=f.issue("reviewer1",False,"")
        ck=f.COOKIE+"="+raw
        with patch.object(d,"app",return_value=[b"ok"]) as legacy:
            self.assertEqual(self.request("/recipes/manage/","POST",{},ck,origin="null")[0],"403 Forbidden")
            legacy.assert_not_called()
        def mock(env,start):
            self.assertEqual(env["HTTP_ORIGIN"],f.ORIGIN)
            self.assertEqual(d.token(),f.active(raw)["csrf"])
            start("200 OK",[("Referrer-Policy","no-referrer")]);return [b"ok"]
        with patch.object(d,"app",side_effect=mock):
            status,h,_=self.request("/recipes/manage/","POST",{},ck,origin="",referer=f.ORIGIN+"/recipes/manage/")
            self.assertEqual(status,"200 OK");self.assertEqual(h["Referrer-Policy"],"same-origin")
    def test_admin_banner_and_create_entry(self):
        from unittest.mock import patch
        for name,role in (("staff1","read"),("reviewer1","admin")):
            raw,_=f.issue(name,False,"")
            ck=f.COOKIE+"="+raw
            def mock(env,start):
                admin=env["PATH_INFO"]=="/recipes/manage/"
                return d.respond(start,"200 OK",d.page("测试","<h1>资料</h1>",admin))
            with patch.object(d,"app",side_effect=mock):
                status,h,body=self.request("/recipes/manage/" if role=="admin" else "/recipes/",cookie=ck)
                self.assertEqual(status,"200 OK")
                if role=="admin":
                    self.assertIn("管理员模式",body);self.assertIn("＋ 新增产品",body)
                    self.assertIn("href='/hq/catalog'",body)
                    _,_,preview=self.request("/recipes/",cookie=ck)
                    self.assertIn("管理员账号 · 员工页面预览",preview)
                else:
                    self.assertIn("员工模式 · 仅查询",body)
                    self.assertNotIn("新增产品",body);self.assertNotIn("/hq/catalog",body)
    def test_rate_limit(self):
        for _ in range(8):f.fail("staff1")
        self.assertTrue(f.blocked("staff1"))
        self.assertFalse(f.blocked("reviewer1"))
    def test_credential_isolation(self):
        cfg=f.accounts()
        self.assertTrue(f.verify("staff1","staff-secret",cfg["staff1"]))
        self.assertFalse(f.verify("reviewer1","staff-secret",cfg["reviewer1"]))
    def test_session_csrf(self):
        raw,_=f.issue("staff1",False,"");s=f.active(raw)
        self.assertEqual(self.request("/recipes/logout","POST",{"csrf":"bad"},f.COOKIE+"="+raw)[0],"403 Forbidden")
        self.assertEqual(self.request("/recipes/logout","POST",{"csrf":s["csrf"]},f.COOKIE+"="+raw)[0],"303 See Other")
        self.assertIsNone(f.active(raw))
if __name__=="__main__":unittest.main(verbosity=2)
