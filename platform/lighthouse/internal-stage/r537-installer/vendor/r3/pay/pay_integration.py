from core import Core,a,unittest,uuid
import sqb_service as pay

class PaymentIntegration(Core):
 def test_verified_payment(self):
  self.order()
  rid=str(uuid.uuid4())
  with a.tx() as db:pay.reserve(db,'BSVM',self.v,self.actor['id'],rid,1234,'terminal')
  with self.assertRaises(a.PaymentError):
   with a.tx() as db:
    a.register_payment(db,self.actor,dict(visit_id=self.v,amount_cents=1234,payment_method='CASH'))
  class Fake:
   terminal_sn='terminal'
   def call(self,*args):
    return dict(result_code='200',biz_response=dict(data=dict(client_sn=rid,
      total_amount='1234',terminal_sn='terminal',sn='12345678',payway='3',order_status='PAID')))
  for _ in range(2):
   result=pay.resolve(a.tx,'BSVM',rid,Fake(),
       lambda db,s,d:a.register_payment(db,s,d,verified=True),self.actor)
   self.assertEqual(result['state'],'PAID')
  with a.db_read() as db:
   self.assertEqual(db.execute('select count(*) from payment_registers where visit_id=?',(self.v,)).fetchone()[0],1)

if __name__=='__main__':unittest.main()
