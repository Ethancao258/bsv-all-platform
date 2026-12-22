import hashlib,hmac,json,sqlite3,sys,tempfile,unittest,uuid
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import sqb
# Source names match the generated overlay.
import importlib.util
spec=importlib.util.spec_from_file_location("sqb_service",Path(__file__).with_name("service.py"))
svc=importlib.util.module_from_spec(spec);spec.loader.exec_module(svc)

class Tests(unittest.TestCase):
 def setUp(self):
  self.db=sqlite3.connect(":memory:");self.db.row_factory=sqlite3.Row
  self.db.executescript("""create table visits(id text,store_id text,status text);
  create table orders(id text,visit_id text);
  create table order_lines(order_id text,price_cents integer,quantity integer,status text);
  create table payment_registers(visit_id text,amount_cents integer,voided integer);
  insert into visits values('v','BSVT','OPEN');
  insert into orders values('o','v');
  insert into order_lines values('o',9800,1,'SERVED');""")
  svc.schema(self.db)
 def tearDown(self): self.db.close()
 def test_payment_signature(self):
  seen=[]
  p=sqb.Payment("v","secret","t","key",lambda *a:seen.append(a) or {})
  p.call("query",{"client_sn":"中文","terminal_sn":"t"})
  _,body,h=seen[0]
  self.assertEqual(h["Authorization"],"t "+hashlib.md5(body+b"key").hexdigest())
 def test_coupon_signature(self):
  seen=[];c=sqb.Coupons("key","secret",lambda *a:seen.append(a) or {})
  c.call("query",dict(clientStoreSn="s",requestId="r",couponCode="123"))
  _,b,h=seen[0]
  expected=hmac.new(b"secret",("|".join([h["X-AccessKey"],h["X-Timestamp"],h["X-Nonce"]])+"|").encode()+b,hashlib.sha256).hexdigest()
  self.assertEqual(h["X-Signature"],expected)
 def test_route(self):
  self.assertEqual(svc.route(self.db,"BSVT"),["SQB","CASH"])
  svc.set_route(self.db,"BSVT",["CASH","SQB"])
  self.assertEqual(svc.route(self.db,"BSVT")[0],"CASH")
  with self.assertRaises(ValueError):svc.set_route(self.db,"BSVT",["UNKNOWN"])
 def test_reserve_idempotent(self):
  rid=str(uuid.uuid4())
  self.assertTrue(svc.reserve(self.db,"BSVT","v","a",rid,9800,"t"))
  self.assertFalse(svc.reserve(self.db,"BSVT","v","a",rid,9800,"t"))
  with self.assertRaises(ValueError):svc.reserve(self.db,"BSVT","v","a",rid,1,"t")
 def test_cross_store(self):
  with self.assertRaises(ValueError):svc.reserve(self.db,"BSVM","v","a",str(uuid.uuid4()),1,"t")
 def test_overpay(self):
  with self.assertRaises(ValueError):svc.reserve(self.db,"BSVT","v","a",str(uuid.uuid4()),9801,"t")
 def test_pending_unique(self):
  svc.reserve(self.db,"BSVT","v","a",str(uuid.uuid4()),1,"t")
  with self.assertRaises(sqlite3.IntegrityError):svc.reserve(self.db,"BSVT","v","a",str(uuid.uuid4()),1,"t")
 def test_state(self):
  d=dict(client_sn="r",total_amount="100",sn="123",payway="3",order_status="PAID",terminal_sn="t")
  resp=dict(result_code="200",biz_response=dict(data=d))
  self.assertEqual(sqb.payment_state(resp,"r",100,"t"),"PAID")
  self.assertEqual(sqb.payment_state(resp,"r",101,"t"),"UNKNOWN")
  self.assertEqual(sqb.payment_state(resp,"r",100,"wrong"),"UNKNOWN")
  d["order_status"]="PAYING"
  self.assertEqual(sqb.payment_state(resp,"r",100,"t"),"UNKNOWN")
 def test_transport_error_not_success(self):
  self.assertEqual(sqb.payment_state({"result_code":"500"},"r",100,"t"),"UNKNOWN")
 def test_coupon_paths(self):
  seen=[];w=sqb.CouponWorkflow(sqb.Coupons("k","s",lambda *a:seen.append(a) or {}),"store")
  w.query("123","a","MEI_TUAN");w.consume("123","b",1,"MEI_TUAN");w.cancel("sn","c",1);w.result("b");w.result("c",True)
  self.assertEqual([x[0].split("/coupon/")[1] for x in seen],
    ["manual/query","manual/consume","cancel","consume/result","cancel/result"])
 def test_reconcile_once(self):
  from contextlib import contextmanager
  @contextmanager
  def tx():
   with self.db:yield self.db
  rid=str(uuid.uuid4())
  svc.reserve(self.db,"BSVT","v","a",rid,9800,"t")
  calls=[]
  class Fake:
   terminal_sn="t"
   def call(self,*args):
    return dict(result_code="200",biz_response=dict(data=dict(client_sn=rid,total_amount="9800",
       terminal_sn="t",sn="123",payway="3",order_status="PAID")))
  def register(db,staff,d):
   calls.append(d);return {"id":"reg1"}
  self.assertEqual(svc.resolve(tx,"BSVT",rid,Fake(),register,{"id":"a"})["state"],"PAID")
  self.assertEqual(svc.resolve(tx,"BSVT",rid,Fake(),register,{"id":"a"})["state"],"PAID")
  self.assertEqual(len(calls),1)
 def test_unknown_keeps_lock(self):
  from contextlib import contextmanager
  @contextmanager
  def tx():
   with self.db:yield self.db
  rid=str(uuid.uuid4());svc.reserve(self.db,"BSVT","v","a",rid,9800,"t")
  class Fake:
   terminal_sn="t"
   def call(self,*args):raise sqb.ProtocolError("timeout")
  self.assertEqual(svc.resolve(tx,"BSVT",rid,Fake(),None,{"id":"a"})["state"],"UNKNOWN")
  with self.assertRaises(sqlite3.IntegrityError):
   svc.reserve(self.db,"BSVT","v","a",str(uuid.uuid4()),9800,"t")
 def test_no_secret_defaults(self):
  with self.assertRaises(sqb.ProtocolError):sqb.Payment("","").call("pay",{})
 def test_live_disabled(self):
  import os
  from unittest.mock import patch
  with patch.dict(os.environ,{"BSV_MODE":"staging","BSV_SQB_LIVE":"1"}):
   with self.assertRaises(ValueError):svc.active()

if __name__=="__main__":unittest.main()
