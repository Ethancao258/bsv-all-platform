import os,tempfile,sys,json,unittest,concurrent.futures,uuid,sqlite3,time
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'payload'))
import app as a, fuse
from bsv_v9_import import ensure_catalog_schema,PRICE_POLICY
class Core(unittest.TestCase):
 def setUp(self):
    self.t=tempfile.TemporaryDirectory()
    self.addCleanup(self.t.cleanup)
    os.environ.update(BSV_CATALOG_READ_SOURCE='postgres',BSV_DB_URL='isolated',BSV_APP_ENV='isolated',BSV_POS_LIVE='1',BSV_POS_FORMAL_CHECKOUT='1',BSV_FUSE_POLICY=json.dumps({'BSVM':dict(cashier=['X'],refund=['X'],report=['X'])}))
    a.DB_PATH=Path(self.t.name)/'db'
    a.init_db()
    with a.tx() as db:
        ensure_catalog_schema(db)
        db.execute("insert into staff(id,staff_code,pin_salt,pin_digest,role) values('X','X','x','x','STAFF')")
        db.execute("insert into bsv_products(id,name,price_cents,demo_only,source_domain,sale_enabled,catalog_sha,price_policy) values('C000001','沙盒',1234,0,'C',1,'sha',?)",(PRICE_POLICY,))
        db.execute("insert into bsv_v9_sync values(1,'','sha','',?)",(json.dumps(dict(sale_projection_ready=True,sale_release_id='test',store_ids=['BSVM','BSVT','BSVS','BSVF'])),))
        for page,k,d in [('C_现场成品','C000001',{'标注售价':'12.34'}),('T_门店注册','BSVM',{'门店ID':'BSVM'})]:
            db.execute("insert into bsv_v9_record values(?,?,'沙盒',1,?,'sha')",(page,k,json.dumps(d)))
        self.actor=dict(session_store_id='BSVM',staff_code='X',role='STAFF',id='X')
        self.seats=[s['id'] for s in a.state(db,self.actor)['seats'] if s['enabled']]
    self.v=None
 def go(self,path,**kw):
    return a.handle_action('/api/'+path,{'_action_id':uuid.uuid4().hex,'visit_id':self.v,**kw},self.actor)
 def open(self):
    self.v=self.go('seats/open',seat_id=self.seats[0])['visit_id']
 def order(self):
    self.open()
    self.go('drafts/add',product_id='C000001')
    self.go('orders/submit',pay_now=False)
    with a.db_read() as db:return a.state(db,self.actor)['production_tasks'][0]['line_id']
 def test_maps(self):
    a.init_db()
    with a.db_read() as db:
        self.assertEqual({r[0] for r in db.execute('select id from stores where layout_ready=1')},{'BSVM','BSVS','BSVT'})
        self.assertEqual(db.execute('pragma integrity_check').fetchone()[0],'ok')
 def test_sale(self):
    lid=self.order()
    for op in ['claim','finished','serve']:self.go('production/'+op,line_id=lid,confirmed_delivered=True)
    self.assertRaises(a.UserError,self.go,'visits/close')
    self.go('checkouts/register',amount_cents=234,payment_method='CASH')
    for n in [1001,1.2,False,-1]: self.assertRaises(a.UserError,self.go,'checkouts/register',amount_cents=n,payment_method='CASH')
    self.go('checkouts/register',amount_cents=1000,payment_method='WECHAT',reference_id='fixture123')
    self.go('visits/close')
    with a.db_read() as db:self.assertEqual(db.execute('select sum(amount) from fuse_money').fetchone()[0],1234)
 def test_demo(self):
    self.open()
    for op in ['checkouts/settle-demo','visits/depart-demo','checkouts/void']:self.assertRaises(a.UserError,self.go,op)
    self.assertRaises(a.UserError,self.go,'drafts/add',product_id='K000001')
 def test_replay(self):
    self.open()
    def add(_):return self.go('drafts/add',product_id='C000001',_action_id='12345678')
    with concurrent.futures.ThreadPoolExecutor(2) as ex:self.assertEqual(len(set(x['draft_id'] for x in ex.map(add,range(2)))),1)
    with a.tx() as db:db.execute('update bsv_products set price_cents=1')
    self.assertRaises(a.UserError,self.go,'orders/submit',pay_now=False)
if __name__=='__main__':unittest.main()
