"""BSV Shouqianba protocol client. No network calls until explicitly invoked."""
import hashlib, hmac, json, secrets, time, urllib.request, ipaddress
from urllib.error import HTTPError, URLError

class ProtocolError(Exception): pass

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ProtocolError("redirect refused")

def post(url, body, headers):
    req=urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.build_opener(NoRedirect).open(req,timeout=15) as resp:
            raw=resp.read(1048577)
        if len(raw)>1048576: raise ProtocolError("response too large")
        obj=json.loads(raw)
        if not isinstance(obj,dict): raise ProtocolError("invalid response")
        return obj
    except (OSError, ValueError, HTTPError, URLError) as e:
        raise ProtocolError("transport or response error; query original transaction") from None

def encode(payload):
    return json.dumps(payload,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")

class Payment:
    BASE="https://vsi-api.shouqianba.com"
    PATHS={"activate":"/terminal/activate","checkin":"/terminal/checkin",
           "pay":"/upay/v2/pay","precreate":"/upay/v2/precreate",
           "query":"/upay/v2/query","refund":"/upay/v2/refund","cancel":"/upay/v2/cancel"}
    def __init__(self,vendor_sn,vendor_key,terminal_sn="",terminal_key="",transport=post,public_ip=None):
        self.vendor_sn,self.vendor_key=vendor_sn,vendor_key
        self.terminal_sn,self.terminal_key=terminal_sn,terminal_key
        self.transport=transport
        self.public_ip=public_ip
    def call(self,op,payload):
        sn,key=(self.vendor_sn,self.vendor_key) if op=="activate" else (self.terminal_sn,self.terminal_key)
        if not sn or not key: raise ProtocolError("missing payment credentials")
        body=encode(payload)
        sig=hashlib.md5(body+key.encode()).hexdigest()
        headers={"Content-Type":"application/json","Authorization":sn+" "+sig}
        if op in ("pay","precreate"):
            try: valid=ipaddress.ip_address(self.public_ip).is_global
            except ValueError: valid=False
            except TypeError: valid=False
            if not valid:raise ProtocolError("verified store public IP required")
            headers["X-Forwarded-For"]=self.public_ip
        return self.transport(self.BASE+self.PATHS[op],body,headers)

class Coupons:
    BASE="https://gateway-smart.shouqianba.com/open-api/v1/coupon/"
    OPS={"query","manual/query","consume","manual/consume","cancel","consume/result","cancel/result"}
    def __init__(self,key,secret,transport=post):
        self.key,self.secret,self.transport=key,secret,transport
    def call(self,op,payload):
        if op not in self.OPS: raise ValueError("unknown operation")
        if not self.key or not self.secret: raise ProtocolError("missing coupon credentials")
        if not payload.get("clientStoreSn") or not payload.get("requestId"): raise ValueError("missing store/requestId")
        body=encode(payload); ts=str(int(time.time()*1000)); nonce=secrets.token_hex(16)
        sig=hmac.new(self.secret.encode(),self.key.encode()+b"|"+ts.encode()+b"|"+nonce.encode()+b"|"+body,hashlib.sha256).hexdigest()
        return self.transport(self.BASE+op,body,{"Content-Type":"application/json","X-AccessKey":self.key,
            "X-Timestamp":ts,"X-Nonce":nonce,"X-Signature":sig})

def payment_state(response, client_sn, cents, terminal_sn):
    """Only a matching authoritative paid response can credit a sale."""
    if str(response.get("result_code"))!="200": return "UNKNOWN"
    biz=response.get("biz_response") or {}
    data=biz.get("data") or {}
    if not isinstance(data,dict): return "UNKNOWN"
    if data.get("client_sn")!=client_sn or str(data.get("total_amount"))!=str(cents): return "UNKNOWN"
    if data.get("terminal_sn") and data["terminal_sn"]!=terminal_sn:return "UNKNOWN"
    if data.get("order_status")=="PAID" and data.get("sn") and str(data.get("payway")) in ("1","3"):
        return "PAID"
    if data.get("order_status") in ("CANCELED","CANCELLED","PAY_FAIL"):return "CLOSED"
    return "UNKNOWN"

def refund(pay,provider_sn,amount,refund_no):
    if type(amount)!=int or amount<=0 or not provider_sn or not 1<=len(refund_no)<=20:
        raise ValueError("invalid refund")
    return pay.call("refund",{"terminal_sn":pay.terminal_sn,"sn":provider_sn,
                            "refund_amount":str(amount),"refund_request_no":refund_no})

def precreate(pay,client_sn,amount,payway):
    if type(amount)!=int or amount<=0 or payway not in ("1","3") or not client_sn:
        raise ValueError("invalid precreate")
    return pay.call("precreate",{"terminal_sn":pay.terminal_sn,"client_sn":client_sn,
                                "total_amount":str(amount),"payway":payway,"subject":"BSV餐饮消费"})

class CouponWorkflow:
    """Protocol operations only. Caller must persist request IDs and enforce authorization."""
    def __init__(self,client,store):
        self.client,self.store=client,store
    def query(self,code,request_id,platform=None):
        p=dict(clientStoreSn=self.store,couponCode=code,requestId=request_id)
        if platform:p["platform"]=platform
        return self.client.call("manual/query" if platform else "query",p)
    def consume(self,code,request_id,count,platform=None):
        if type(count)!=int or not 1<=count<=99:raise ValueError("invalid count")
        p=dict(clientStoreSn=self.store,couponCode=code,requestId=request_id,count=count)
        if platform:p["platform"]=platform
        return self.client.call("manual/consume" if platform else "consume",p)
    def cancel(self,order_id,request_id,count):
        if type(count)!=int or count<1:raise ValueError("invalid count")
        return self.client.call("cancel",dict(clientStoreSn=self.store,sqbOrderId=order_id,
                                              requestId=request_id,count=count))
    def result(self,request_id,cancel=False):
        return self.client.call("cancel/result" if cancel else "consume/result",
                                dict(clientStoreSn=self.store,requestId=request_id))
