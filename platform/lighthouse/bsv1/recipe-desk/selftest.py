"""Fast isolated checks, no network and no business DB writes."""
import unittest,os,json,base64,io
from unittest.mock import patch
from urllib.parse import urlencode
from contextlib import contextmanager
import recipe_desk as a
from decimal import Decimal

class Cursor:
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def execute(self,*args):pass
class Conn:
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def cursor(self):return Cursor()
    def commit(self):pass
class Tests(unittest.TestCase):
    def setUp(self):
        os.environ["BSV_RECIPE_ACCOUNTS"]=json.dumps({"read":a.account("reviewer1","staff-pass"),"admin":a.account("recipe-admin","admin-pass")})
        os.environ["BSV_RECIPE_CSRF"]="test"
        self.row={"id":"C000001","name":"测试示例","en":"","recipe_text":"原始制作资料","prep_steps_full":"步骤","glassware":"杯","method":"方法","notes":"","allergen":"","rows":[],"digest":"d"*64}
    def req(self,path="/recipes/",mode=None,method="GET",query="",form=None,origin=a.ORIGIN):
        data=urlencode(form or {}).encode()
        env={"PATH_INFO":path,"REQUEST_METHOD":method,"QUERY_STRING":query,"CONTENT_LENGTH":str(len(data)),"wsgi.input":io.BytesIO(data),"HTTP_ORIGIN":origin,"BSV_RECIPE_ACTOR":"local:recipe-admin"}
        if mode:env["HTTP_AUTHORIZATION"]="Basic "+base64.b64encode(mode.encode()).decode()
        response=[]
        body=b"".join(a.app(env,lambda status,headers:response.append((status,headers)))).decode()
        return response[0][0],body
    def test_auth(self):
        self.assertTrue(a.auth("Basic "+base64.b64encode(b"reviewer1:staff-pass").decode(),"read"))
        self.assertEqual(self.req()[0],"401 Unauthorized")
        self.assertEqual(self.req("/recipes/manage/","reviewer1:staff-pass")[0],"401 Unauthorized")
        self.assertEqual(self.req(mode="reviewer1:staff-pass",method="POST")[0],"405 Method Not Allowed")
    def test_source_and_published(self):
        with patch.object(a,"conn",return_value=Conn()),patch.object(a,"current",return_value="a"*64),patch.object(a,"recipe",return_value=self.row),patch.object(a,"latest",return_value=None):
            code,body=self.req(mode="reviewer1:staff-pass",query="id=C000001&store=BSVT")
            self.assertEqual(code,"200 OK");self.assertIn("尚未由总部",body);self.assertIn("通州",body);self.assertNotIn("保存并发布",body)
        with patch.object(a,"conn",return_value=Conn()),patch.object(a,"current",return_value="a"*64),patch.object(a,"recipe",return_value=self.row),patch.object(a,"latest",return_value={"revision_id":5,"source_digest":"d"*64,"instructions":"真实说明<script>"}):
            code,body=self.req(mode="reviewer1:staff-pass",query="id=C000001")
            self.assertIn("已发布营业制作说明 · V5",body);self.assertIn("&lt;script&gt;",body)
    def test_location_scope(self):
        self.row["locator"]="原位置指引"
        with patch.object(a,"conn",return_value=Conn()),patch.object(a,"current",return_value="a"*64),patch.object(a,"recipe",return_value=self.row),patch.object(a,"latest",return_value={"revision_id":5,"source_digest":"d"*64,"instructions":"真实说明","store_notes":{"BSVM":"密云实际位置","BSVT":"通州实际位置"}}):
            code,body=self.req(mode="reviewer1:staff-pass",query="id=C000001&store=BSVT")
            self.assertEqual(code,"200 OK");self.assertIn("通州实际位置",body);self.assertNotIn("密云实际位置",body);self.assertIn("原位置指引",body)
            code,body=self.req("/recipes/manage/","recipe-admin:admin-pass",query="id=C000001&saved=5")
            self.assertIn("已写入服务器中央数据库",body);self.assertIn("location_BSVM",body)
    def test_admin_publish(self):
        form={"id":"C000001","source":"a"*64,"digest":"d"*64,"expected":"0","csrf":a.token(),"instructions":"测试说明","confirm":"yes"}
        with patch.object(a,"conn",return_value=Conn()),patch.object(a,"current",return_value="a"*64),patch.object(a,"save_snapshot",return_value=11),patch.object(a,"publish",return_value=1) as publish:
            self.assertEqual(self.req("/recipes/manage/","recipe-admin:admin-pass","POST",form=form,origin="https://other.invalid")[0],"403 Forbidden")
            publish.assert_not_called()
            self.assertEqual(self.req("/recipes/manage/","recipe-admin:admin-pass","POST",form=form)[0],"303 See Other")
            publish.assert_called_once()
    def test_preserve_stale_and_history(self):
        rev={"revision_id":7,"source_digest":"e"*64,"instructions":"旧人工资料","store_notes":{"BSVM":"旧密云位置","BSVT":"旧通州位置"}}
        with patch.object(a,"conn",return_value=Conn()),patch.object(a,"current",return_value="a"*64),patch.object(a,"recipe",return_value=self.row),patch.object(a,"latest",return_value=rev):
            code,body=self.req(mode="reviewer1:staff-pass",query="id=C000001&store=BSVT")
            self.assertIn("旧人工资料",body);self.assertIn("待重新确认",body);self.assertIn("旧通州位置",body);self.assertNotIn("旧密云位置",body)
            self.assertNotIn("已发布营业制作说明",body)
            with patch.object(a,"drafts",return_value=[{"draft_id":9,"instructions":"未发布草稿","store_notes":{"BSVM":"草稿位置"}}]):
                code,body=self.req("/recipes/manage/","recipe-admin:admin-pass",query="id=C000001&draft=9")
                self.assertIn("未发布草稿",body);self.assertIn("草稿位置",body);self.assertIn("保存草稿",body)
    def test_export_all_admin_only(self):
        class ExportCursor(Cursor):
            def fetchall(self):return [{"record":{"instructions":"人工输入","product_id":"C999999"}}]
        class ExportConn(Conn):
            def cursor(self):return ExportCursor()
        with patch.object(a,"conn",return_value=ExportConn()),patch.object(a,"current",return_value="a"*64):
            code,body=self.req("/recipes/manage/","recipe-admin:admin-pass",query="export=1")
            self.assertEqual(code,"200 OK");data=json.loads(body)
            self.assertEqual(data["recipe_desk_revision"][0]["product_id"],"C999999")
            self.assertEqual(data["recipe_desk_draft_snapshot"][0]["instructions"],"人工输入")
            self.assertEqual(self.req("/recipes/manage/","reviewer1:staff-pass",query="export=1")[0],"401 Unauthorized")
    def test_conflict_preserves_snapshot(self):
        f={"id":"C000001","source":"a"*64,"digest":"d"*64,"expected":"0","csrf":a.token(),"instructions":"待保存","confirm":"yes","action":"publish"}
        with patch.object(a,"conn",return_value=Conn()),patch.object(a,"current",return_value="a"*64),patch.object(a,"save_snapshot",return_value=11) as save,patch.object(a,"publish",side_effect=ValueError("已有更新")) as publish:
            code,body=self.req("/recipes/manage/","recipe-admin:admin-pass","POST",form=f)
            self.assertEqual(code,"409 Conflict");self.assertIn("draft=11",body);self.assertIn("本次输入已保存在",body)
            save.assert_called_once();publish.assert_called_once()
            publish.reset_mock();f["action"]="draft";f.pop("confirm")
            self.assertEqual(self.req("/recipes/manage/","recipe-admin:admin-pass","POST",form=f)[0],"303 See Other")
            publish.assert_not_called()
    def test_stale_source_and_revision(self):
        cur=Cursor()
        with patch.object(a,"recipe",return_value=self.row),patch.object(a,"current",return_value="a"*64),patch.object(a,"latest",return_value={"revision_id":2}):
            with self.assertRaises(ValueError):a.publish(cur,"C000001","a"*64,"d"*64,"1","说明")
            with self.assertRaises(ValueError):a.publish(cur,"C000001","a"*64,"e"*64,"2","说明")
if __name__=="__main__":unittest.main(verbosity=2)
