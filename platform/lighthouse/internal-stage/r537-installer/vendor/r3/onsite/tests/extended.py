from core import a,fuse,Core,os,root,json,unittest,sqlite3,uuid,time
import channels as c
class Extra(Core):
 def test_projection(self):
    with a.tx() as db:
        db.execute("UPDATE bsv_v9_sync SET summary_json=?", (json.dumps(dict(store_ids=['BSVT'],sale_projection_ready=True,sale_release_id='other-store')),))
        assert not any(i['sale_enabled'] for i in a.catalog_for_store(db,'BSVM'))
    self.assertRaises(a.UserError,self.open)
    with a.tx() as db:db.execute("UPDATE bsv_v9_sync SET summary_json='{}'")
    self.assertRaises(a.UserError,self.open)
 def test_refund(self):
    self.test_sale()
    with a.db_read() as db:ref=db.execute("select id from fuse_money where amount=1000").fetchone()[0]
    self.go('pos/refund-register',original=ref,cents=900)
    self.assertRaises(a.UserError,self.go,'pos/refund-register',original=ref,cents=101)
    with a.db_read() as db:self.assertEqual(fuse.summary(db,'BSVM','2000','2099')['net'],334)
 def test_voucher(self):
    self.order()
    data=dict(provider='美团',ref='ORD1000',state='PENDING')
    self.go('pos/voucher',**data)
    self.assertRaises(a.UserError,self.go,'pos/voucher',**data)
    self.actor['session_store_id']='BSVS'
    self.assertRaises(a.UserError,self.go,'pos/voucher',**dict(data,state='MANUAL'))
    self.actor['session_store_id']='BSVM'
    self.go('pos/voucher',**dict(data,state='MANUAL'))
    with a.db_read() as db:self.assertEqual(fuse.vouchers(db,self.v),[])
 def test_boundary(self):
    self.assertEqual(fuse.business('2026-01-31T18:59:59Z',180),'2026-01-31')
    self.assertEqual(fuse.business('2026-01-31T19:00:00Z',180),'2026-02-01')
    self.assertIn(b"'=TEST",fuse.csv_bytes([['=TEST']]))
 def test_bundle(self):
    p=dict(product_id='K000001',sale_approved=True,revision='r',cents=101,slots=[dict(choices=[dict(approved=True,product_id='C000001',revision='v')],quantity=2,weight=1)]*2)
    self.assertRaises(ValueError,fuse.expand_bundle,p,['C000002']*2,1)
    b=fuse.expand_bundle(p,['C000001']*2,1)
    self.assertEqual([x['refundable'] for x in b['children']],[51,50])
 def test_channels(self):
    with a.tx() as db:
        c.journal(db)
        args=['a','BSVM','v','sqb','m',100]
        self.assertTrue(c.begin(db,*args))
        self.assertFalse(c.begin(db,*args))
        c.resolve_query(db,'a','BSVM','sqb','m',100,'UNKNOWN')
    with a.tx() as db:
        self.assertRaises(sqlite3.IntegrityError,c.begin,db,'b','BSVM','v','other','m',100)
        args=['a','BSVM','sqb','m',100,'VERIFIED','r']
        self.assertTrue(c.resolve_query(db,*args))
        self.assertFalse(c.resolve_query(db,*args))
        self.assertRaises(ValueError,c.resolve_query,db,*args[:5],'FAILED')
    self.assertRaises(PermissionError,c.Disabled('shouqianba').pay)
 def test_scope(self):
    scope=dict(tr_code='TRA0001',shift_id='POS_NO_ATTENDANCE_CONTEXT_V1',device_id='d',role='STAFF',store_id='BSVM')
    self.assertRaises(a.UserError,a.Handler.check_attendance,None,dict(self.actor,authority=scope))
    self.assertFalse(a.device_pos.same_authority(scope,dict(scope,device_id='other')))
    self.assertNotEqual(a.device_pos.fingerprint('/x',dict(cents=1),scope),a.device_pos.fingerprint('/x',dict(cents=2),scope))
 def test_signature(self):
    from cryptography.hazmat.primitives.asymmetric import rsa,padding
    from cryptography.hazmat.primitives import hashes,serialization
    import base64
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    pem=key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
    body=c.encode({'x':1},'a','b')[0]
    sig=base64.b64encode(key.sign(body,padding.PKCS1v15(),hashes.SHA256()))
    c.verify_sqb_callback(body,sig,pem)
    from cryptography.exceptions import InvalidSignature
    self.assertRaises(InvalidSignature,c.verify_sqb_callback,body+b'x',sig,pem)
 def test_race(self):
    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor(2) as ex:
        ids=list(ex.map(lambda _:self.go('seats/open',seat_id=self.seats[0])['visit_id'],range(2)))
    self.assertEqual(ids[0],ids[1])
 def test_sold_out(self):
    self.open()
    with a.tx() as db:db.execute("update bsv_v9_sync set summary_json='{}'")
    self.assertRaises(a.UserError,self.go,'drafts/add',product_id='C000001')
 def test_transfer_clean(self):
    self.order()
    self.go('visits/transfer',source_seat_id=self.seats[0],target_seat_id=self.seats[1])
    self.go('housekeeping/clean-seat',seat_id=self.seats[0],confirmed=True)
    with a.tx() as db:
        self.assertEqual(fuse.amounts(db,self.v),(1234,0))
        db.execute("update bathrooms set monitor_started_at='2024-01-01T00:00:00+00:00' where store_id='BSVM'")
    a.report_escalations('BSVM');a.report_escalations('BSVM')
    with a.db_read() as db:
        b=db.execute("select id from bathrooms where store_id='BSVM'").fetchone()[0]
        self.assertEqual(db.execute('select count(*) from alert_escalations where entity_id=?',(b,)).fetchone()[0],1)
    self.assertRaises(a.UserError,self.go,'housekeeping/clean-bathroom',bathroom_id=b,checks={})
    self.go('housekeeping/clean-bathroom',bathroom_id=b,checks=dict(paper=True,toilet=True,sink=True,floor_trash=True))
if __name__=='__main__':unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Extra)).wasSuccessful() or exit(1)
