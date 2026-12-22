"""Inactive network boundary. No credentials or network requests in this release."""
import base64,hashlib,json,re
OPERATIONS=('pay','query','refund','verify_callback','voucher_prepare','voucher_redeem','voucher_query','voucher_reverse','reconcile')
PROVIDERS=('shouqianba','wechat','alipay','meituan','dianping','douyin','lakala')
class Disabled:
    def __init__(self,provider):
        if provider not in PROVIDERS:raise ValueError()
        self.provider=provider
    def capabilities(self):return dict.fromkeys(OPERATIONS,'BLOCKED')
    def validate_config(self):return False
    def __getattr__(self,name):
        if name not in OPERATIONS:raise AttributeError(name)
        def blocked(*args,**kwargs):raise PermissionError('CHANNEL_NOT_LIVE')
        return blocked

def reconcile(expected,statement):
    """Map (provider, merchant, external ID) to integer net fen."""
    return [(key,expected.get(key),statement.get(key)) for key in sorted(set(expected)|set(statement)) if key not in expected or key not in statement or expected[key]!=statement[key]]

def journal(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS fuse_attempt(id TEXT PRIMARY KEY,store TEXT,visit TEXT,provider TEXT,merchant TEXT,amount INTEGER,state TEXT,external TEXT,UNIQUE(provider,merchant,external));
    CREATE UNIQUE INDEX IF NOT EXISTS one_pending ON fuse_attempt(store,visit) WHERE state IN ('PENDING','UNKNOWN','PROCESSING');
    """)
def begin(db,attempt,store,visit,provider,merchant,amount):
    fen(amount)
    old=db.execute('select store,visit,provider,merchant,amount from fuse_attempt where id=?',(attempt,)).fetchone()
    if old:
        if tuple(old)!=(store,visit,provider,merchant,amount):raise ValueError('CONFLICT')
        return False
    db.execute("insert into fuse_attempt values(?,?,?,?,?,?,'PENDING',NULL)",(attempt,store,visit,provider,merchant,amount))
    return True
def resolve_query(db,attempt,store,provider,merchant,amount,state,external=None):
    """Only for authenticated, normalized query results. Never called by browser."""
    if state not in ('UNKNOWN','VERIFIED','FAILED') or (state=='VERIFIED' and not external):raise ValueError('INVALID')
    row=db.execute('select store,provider,merchant,amount,state,external from fuse_attempt where id=?',(attempt,)).fetchone()
    if not row or tuple(row[:4])!=(store,provider,merchant,amount):raise ValueError('SCOPE')
    if row[4] in ('VERIFIED','FAILED'):
        if (row[4],row[5])!=(state,external):raise ValueError('TERMINAL')
        return False
    return bool(db.execute('update fuse_attempt set state=?,external=? where id=? and state=?',(state,external,attempt,row[4])).rowcount)
BASE = 'https://vsi-api.shouqianba.com'
PATHS = {'activate':'/terminal/activate','checkin':'/terminal/checkin',
         'pay':'/upay/v2/pay','precreate':'/upay/v2/precreate',
         'query':'/upay/v2/query','refund':'/upay/v2/refund',
         'cancel':'/upay/v2/cancel'}

def encode(payload, sn, key):
    raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    sig = hashlib.md5(raw + key.encode('utf-8')).hexdigest()
    return raw, {'Content-Type':'application/json','Authorization':sn+' '+sig}

def fen(n):
    if type(n) is not int or not 0 < n <= 9999999999:
        raise ValueError('INVALID_AMOUNT')
    return str(n)

def payment_payload(terminal, attempt, amount, operator, notify, *, code=None, wallet=None):
    if not re.fullmatch(r'[A-Za-z0-9]{1,32}', attempt):
        raise ValueError('INVALID_ATTEMPT')
    p = dict(terminal_sn=terminal, client_sn=attempt, total_amount=fen(amount),
             subject='BSV门店消费', operator=operator, notify_url=notify)
    if len(operator.encode('utf-8')) > 32 or len(notify.encode('utf-8')) > 128:
        raise ValueError('FIELD_TOO_LONG')
    if code is not None and wallet is None:
        if not code or len(code.encode('utf-8')) > 32:
            raise ValueError('INVALID_CODE')
        p['dynamic_id'] = code
        return 'pay', p
    if code is None and wallet in ('2','3'):
        p['payway'] = wallet
        return 'precreate', p
    raise ValueError('INVALID_MODE')

def query_payload(terminal, attempt, refund_no=None):
    p = dict(terminal_sn=terminal, client_sn=attempt)
    if refund_no is not None: p['refund_request_no'] = refund_no
    return p

def refund_payload(terminal, attempt, refund_no, amount, operator):
    if not re.fullmatch(r'[A-Za-z0-9]{1,20}', refund_no):
        raise ValueError('INVALID_REFUND_ID')
    return dict(terminal_sn=terminal, client_sn=attempt,
                refund_request_no=refund_no, refund_amount=fen(amount), operator=operator)
def verify_sqb_callback(raw, signature, trusted_pem):
    from cryptography.hazmat.primitives import hashes,serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    key = serialization.load_pem_public_key(trusted_pem)
    key.verify(base64.b64decode(signature, validate=True), raw,
               padding.PKCS1v15(), hashes.SHA256())
