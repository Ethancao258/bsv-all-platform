"""Durable POS payment coordination. Connections supplied by the existing POS tx()."""
import json, os, stat, time, uuid
from pathlib import Path
from sqb import Payment, Coupons, ProtocolError, payment_state

def schema(db):
    for sql in (
      "CREATE TABLE IF NOT EXISTS sqb_routes(store TEXT PRIMARY KEY, preference TEXT NOT NULL)",
      """CREATE TABLE IF NOT EXISTS sqb_tx(
       id TEXT PRIMARY KEY, store TEXT NOT NULL, visit TEXT NOT NULL, actor TEXT NOT NULL,
       cents INTEGER NOT NULL CHECK(cents>0), terminal TEXT NOT NULL, state TEXT NOT NULL,
       provider_sn TEXT, register_id TEXT, created INTEGER NOT NULL)""",
      "CREATE UNIQUE INDEX IF NOT EXISTS sqb_one_pending ON sqb_tx(visit) WHERE state IN ('PENDING','UNKNOWN')",
      """CREATE TABLE IF NOT EXISTS sqb_coupon_ops(
       id TEXT PRIMARY KEY, store TEXT NOT NULL, visit TEXT NOT NULL, actor TEXT NOT NULL,
       operation TEXT NOT NULL, state TEXT NOT NULL, created INTEGER NOT NULL)"""
    ): db.execute(sql)

def config():
    p=Path(os.environ.get("BSV_SQB_CONFIG","/etc/bsv-all/sqb.json"))
    st=p.stat()
    if not stat.S_ISREG(st.st_mode) or p.is_symlink() or st.st_mode & 0o077 or st.st_uid not in (0,os.geteuid()):
        raise ProtocolError("unsafe credential file permissions")
    return json.loads(p.read_text())

def client(store):
    c=config(); s=c["stores"][store]
    p=Payment(c["vendor_sn"],c["vendor_key"],s["terminal_sn"],s["terminal_key"],public_ip=s.get("public_ip"))
    p.device_id=s["device_id"]
    return p

def route(db,store):
    row=db.execute("SELECT preference FROM sqb_routes WHERE store=?",(store,)).fetchone()
    return json.loads(row[0]) if row else ["SQB","CASH"]

def set_route(db,store,order):
    if not isinstance(order,list) or sorted(order)!=["CASH","SQB"]:
        raise ValueError("仅可排序已实现的收款方式")
    db.execute("INSERT INTO sqb_routes VALUES(?,?) ON CONFLICT(store) DO UPDATE SET preference=excluded.preference",
               (store,json.dumps(order)))

def valid_id(value):
    try:
        u=uuid.UUID(value)
        return u.version==4 and str(u)==value
    except (ValueError,TypeError,AttributeError):return False

def reserve(db,store,visit,actor,request_id,cents,terminal):
    if not valid_id(request_id) or type(cents)!=int or cents<=0:raise ValueError("请求编号或金额无效")
    old=db.execute("SELECT * FROM sqb_tx WHERE id=?",(request_id,)).fetchone()
    if old:
        if (old['store'],old['visit'],old['actor'],old['cents'],old['terminal'])!=(store,visit,actor,cents,terminal):
            raise ValueError("请求编号冲突")
        return False
    v=db.execute("SELECT status FROM visits WHERE id=? AND store_id=?",(visit,store)).fetchone()
    if not v or v[0]!="OPEN":raise ValueError("桌次不可收款")
    total=db.execute("""SELECT coalesce(sum(l.price_cents*l.quantity),0) FROM order_lines l
      JOIN orders o ON o.id=l.order_id WHERE o.visit_id=? AND l.status IN ('PENDING','SERVED')""",(visit,)).fetchone()[0]
    paid=db.execute("SELECT coalesce(sum(amount_cents),0) FROM payment_registers WHERE visit_id=? AND voided=0",(visit,)).fetchone()[0]
    if cents>total-paid:raise ValueError("超过待收金额")
    db.execute("INSERT INTO sqb_tx VALUES(?,?,?,?,?,?,?,NULL,NULL,?)",
               (request_id,store,visit,actor,cents,terminal,"PENDING",int(time.time())))
    return True

def read(db,store,rid):
    row=db.execute("SELECT * FROM sqb_tx WHERE id=? AND store=?",(rid,store)).fetchone()
    if not row:raise ValueError("交易不存在")
    return dict(row)

def mark(db,store,rid,state,sn=None,register=None):
    db.execute("""UPDATE sqb_tx SET state=?,provider_sn=coalesce(?,provider_sn),
      register_id=coalesce(?,register_id) WHERE id=? AND store=? AND state IN ('PENDING','UNKNOWN')""",
      (state,sn,register,rid,store))

def active():
    if os.environ.get("BSV_MODE")=="staging" or os.environ.get("BSV_SQB_LIVE")!="1":raise ValueError("收钱吧真实交易未启用")

def resolve(tx,store,rid,pay,register,staff):
    """Query first; register must be existing POS register_payment within same transaction."""
    with tx() as db: row=read(db,store,rid)
    if pay.terminal_sn!=row["terminal"]:raise ValueError("终端已变更，请人工核账")
    if row["state"] not in ("PENDING","UNKNOWN"):return {"id":rid,"state":row["state"]}
    try:
        response=pay.call("query",{"client_sn":rid,"terminal_sn":row["terminal"]})
        state=payment_state(response,rid,row["cents"],row["terminal"])
        data=(response.get("biz_response") or {}).get("data") or {}
    except ProtocolError:state,data="UNKNOWN",{}
    with tx() as db:
        current=read(db,store,rid)
        if current["state"] not in ("PENDING","UNKNOWN"):return {"id":rid,"state":current["state"]}
        if state=="PAID":
            method={"1":"ALIPAY","3":"WECHAT"}[str(data["payway"])]
            # The original actor is recorded in sqb_tx; current authorized actor records recovery.
            mark(db,store,rid,"PAID",str(data["sn"]))
            result=register(db,staff,{"visit_id":row["visit"],"amount_cents":row["cents"],
                "payment_method":method,"reference_id":str(data["sn"])})
            db.execute("UPDATE sqb_tx SET register_id=? WHERE id=?",(result["id"],rid))
        else:mark(db,store,rid,state)
    return {"id":rid,"state":state}

def start(tx,store,staff,body,pay,register):
    active()
    rid=body.get("request_id");visit=body.get("visit_id");cents=body.get("amount_cents");code=body.get("payment_code")
    if not isinstance(code,str) or not code.isdigit() or not 8<=len(code)<=40:raise ValueError("付款码格式无效")
    with tx() as db: fresh=reserve(db,store,visit,staff["id"],rid,cents,pay.terminal_sn)
    if fresh:
        try:
            pay.call("pay",{"client_sn":rid,"terminal_sn":pay.terminal_sn,"total_amount":str(cents),
                            "dynamic_id":code,"device_id":pay.device_id,"subject":"BSV餐饮消费"})
        except ProtocolError:pass
        # Never retry the debit here. Query the persisted merchant order number.
    return resolve(tx,store,rid,pay,register,staff)

def checkin(pay,device_id,os_info,sdk_version):
    return pay.call("checkin",dict(terminal_sn=pay.terminal_sn,device_id=device_id,
                                  os_info=os_info,sdk_version=sdk_version))
