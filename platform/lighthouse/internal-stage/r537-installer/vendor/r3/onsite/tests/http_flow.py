from core import *
import threading,http.client,http.cookies,statistics
class Authority:
    allowed=True
    @staticmethod
    def authorize_device(session,store,device,token,action):
        if not Authority.allowed or store!=getattr(Authority,'store','BSVM'):return dict(allowed=False,reason='STORE_UNAUTHORIZED')
        return dict(allowed=True,tr_code='TRA0001',device_id=device,store_id=store,role='STAFF',shift_id='POS_NO_ATTENDANCE_CONTEXT_V1')
os.environ['BSV_POS_DEVICE_REQUIRED']='1'
os.environ['BSV_POS_IDENTITY_REQUIRED']='1'
os.environ['BSV_POS_INTERNAL_STAGE']='1'
a.identity_client=lambda:Authority
case=Core()
case.setUp()
os.environ['BSV_FUSE_POLICY']=json.dumps({'BSVM':dict(cashier=['TRA0001'])})
server=a.ThreadingHTTPServer(('127.0.0.1',0),a.Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
jar=http.cookies.SimpleCookie('bsv_identity_session=synthetic; bsv_csrf=sandbox')
def req(url,body=None,status=200,csrf='',origin='https://admin.bsvm.cn'):
    conn=http.client.HTTPConnection(*server.server_address,timeout=4)
    headers={'Host':'admin.bsvm.cn','Origin':origin,'Content-Type':'application/json','Cookie':'; '.join(k+'='+v.value for k,v in jar.items()),'X-CSRF-Token':'sandbox','X-BSV-CSRF':csrf}
    conn.request('POST' if body is not None else 'GET','/api/'+url,json.dumps(body) if body is not None else None,headers)
    response=conn.getresponse()
    for k,v in response.getheaders():
        if k.lower()=='set-cookie':jar.load(v)
    j=json.loads(response.read())
    conn.close()
    assert response.status==status,(url,response.status,j.get('error'))
    return j
login=dict(store_id='BSVM',confirmed_store_id='BSVM',device_id='sandbox',device_token='z'*30)
req('pos/device-login',login,403,origin='https://wrong.invalid')
req('pos/device-login',dict(login,store_id='BSVF',confirmed_store_id='BSVF'),403)
req('pos/device-login',login)
s=req('state')
def post(url,code=200,**data):
    return req(url,{'_action_id':uuid.uuid4().hex,**data},code,s['csrf'])
req('seats/open',{},403)
seat=case.seats[0]
v=post('seats/open',seat_id=seat)['visit_id']
aid=uuid.uuid4().hex
d=post('drafts/add',visit_id=v,product_id='C000001',_action_id=aid)['draft_id']
assert req('pos/commands/'+aid)['status']=='CONFIRMED'
post('drafts/add',409,visit_id=v,product_id='C000002',_action_id=aid)
post('orders/submit',409,visit_id=v,pay_now=False,draft_ids=[])
post('orders/submit',visit_id=v,pay_now=False,draft_ids=[d])
lid=req('state')['production_tasks'][0]['line_id']
for op in ['claim','finished','serve']:post('production/'+op,line_id=lid,confirmed_delivered=True)
post('checkouts/register',visit_id=v,payment_method='CASH',amount_cents=1234)
post('visits/close',visit_id=v)
assert req('receipt?visit_id='+v)['registrations'][0]['amount_cents']==1234
times=[]
for _ in range(30):
    start=time.monotonic()
    req('state')
    times.append(time.monotonic()-start)
Authority.store='BSVF'
req('pos/device-login',dict(login,store_id='BSVF',confirmed_store_id='BSVF'))
s=req('state');fstate=s
if fstate['seats']:
    post('seats/open',409,seat_id=fstate['seats'][0]['id'])
Authority.allowed=False
req('state',status=403)
server.shutdown();server.server_close()
print('PASS HTTP simulated identity, real POS handler/SQLite, n=30 state p95 ms',round(sorted(times)[28]*1000,2))
case.doCleanups()
