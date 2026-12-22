"""POS-FUSE. Monetary values are integer fen throughout."""
import csv,io,os,json,re
from datetime import datetime,timedelta,timezone
ZONE=timezone(timedelta(hours=8))
def business(ts,cut):
    if type(cut)!=int or not 0<=cut<1440:raise ValueError('cut')
    return (datetime.fromisoformat(ts.replace('Z','+00:00')).astimezone(ZONE)-timedelta(minutes=cut)).date().isoformat()
def policy(store):
    return json.loads(os.environ.get('BSV_FUSE_POLICY','{}')).get(store,{})
def grant(staff,key):
    return staff.get('authority',{}).get('tr_code',staff['id']) in policy(staff['session_store_id']).get(key,[])
def schema(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS fuse_money(id TEXT PRIMARY KEY,visit TEXT NOT NULL REFERENCES visits(id),store TEXT NOT NULL,actor TEXT NOT NULL,kind TEXT NOT NULL,amount INTEGER NOT NULL,channel TEXT NOT NULL,day TEXT NOT NULL,cut INTEGER NOT NULL,stamp TEXT NOT NULL,original TEXT);
    CREATE INDEX IF NOT EXISTS fuse_report ON fuse_money(store,day);
    CREATE TABLE IF NOT EXISTS fuse_voucher(visit TEXT NOT NULL REFERENCES visits(id),provider TEXT NOT NULL,ref TEXT NOT NULL,status TEXT NOT NULL,actor TEXT NOT NULL,stamp TEXT NOT NULL,PRIMARY KEY(provider,ref));
    CREATE TABLE IF NOT EXISTS fuse_claim(line TEXT PRIMARY KEY,device TEXT NOT NULL);
    """)
def money(db,staff,pid,v,method,amount,stamp,original=None):
    store=staff['session_store_id']
    cut=policy(store).get('cut',180)
    db.execute('INSERT INTO fuse_money VALUES(?,?,?,?,?,?,?,?,?,?,?)',(pid,v,store,staff['id'],'REFUND_REGISTER' if original else 'REGISTER',amount,method,business(stamp,cut),cut,stamp,original))
def amounts(db,v):
    total=db.execute("SELECT coalesce(sum(price_cents*quantity),0) FROM order_lines l JOIN orders o ON o.id=l.order_id WHERE o.visit_id=? AND l.status IN ('PENDING','SERVED')",(v,)).fetchone()[0]
    paid=db.execute("SELECT coalesce(sum(amount_cents),0) FROM payment_registers WHERE visit_id=? AND voided=0",(v,)).fetchone()[0]
    return total,paid
def vouchers(db,v):
    return [dict(x) for x in db.execute("SELECT provider,status,substr(ref,-4) tail FROM fuse_voucher WHERE visit=? AND status='PENDING'",(v,))]
def summary(db,store,start,end):
    if not start or not end or start>end:raise ValueError('日期范围无效')
    rows=[dict(r) for r in db.execute("""SELECT day,channel,kind,sum(amount) cents,count(*) n FROM fuse_money WHERE store=? AND day BETWEEN ? AND ? GROUP BY day,channel,kind ORDER BY day DESC""",(store,start,end))]
    return dict(rows=rows,net=sum(r['cents'] for r in rows),basis='人工登记净额，未核验，未归属个人')
def csv_bytes(rows):
    out=io.StringIO()
    writer=csv.writer(out)
    for row in rows:writer.writerow(["'"+v if isinstance(v,str) and re.match(r'^[\s=+@-]',v) else v for v in row])
    return out.getvalue().encode('utf-8-sig')
def allocate(cents,weights):
    if type(cents)!=int or cents<0 or not weights or any(type(w)!=int or w<=0 for w in weights):raise ValueError()
    total=sum(weights)
    parts=[divmod(cents*w,total) for w in weights]
    result=[x for x,_ in parts]
    for i in sorted(range(len(parts)),key=lambda i:-parts[i][1])[:cents-sum(result)]:result[i]+=1
    return result
def expand_bundle(contract,picks,quantity):
    """Commercial contract supplied only by a future authenticated release reader."""
    if not (contract.get('sale_approved') is True and contract.get('revision') and re.fullmatch(r'K\d{6}',contract['product_id'])):raise ValueError('unapproved')
    if type(quantity)!=int or not 1<=quantity<=99:raise ValueError('quantity')
    slots=contract['slots']
    if not slots or len(slots)!=len(picks):raise ValueError('choices')
    children=[]
    for slot,pid in zip(slots,picks):
        option,=[x for x in slot['choices'] if x['product_id']==pid and x.get('approved') is True]
        n=slot['quantity']
        if type(n)!=int or n<=0 or not re.fullmatch(r'C\d{6}',pid):raise ValueError('item')
        children.append(dict(product_id=pid,quantity=n*quantity,recipe=option['revision'],charge=0))
    price=contract['cents']
    if type(price)!=int or price<=0:raise ValueError('price')
    total=quantity*price
    for row,cents in zip(children,allocate(total,[x['weight'] for x in slots])):row['refundable']=cents
    return dict(product_id=contract['product_id'],revision=contract['revision'],charge=total,children=children)
def report(db,store,start,end,offset=0):
    from datetime import date
    date.fromisoformat(start);date.fromisoformat(end)
    if offset<0:raise ValueError()
    result=summary(db,store,start,end)
    where=' from fuse_money m join visits v on v.id=m.visit and v.store_id=m.store where m.store=? and m.day between ? and ?'
    args=(store,start,end)
    result['count']=db.execute('select count(*)'+where,args).fetchone()[0]
    result['events']=[dict(row) for row in db.execute('select m.id,m.visit,m.day,m.stamp,m.amount,m.kind,m.channel,v.seat_label_snapshot seat'+where+' order by m.stamp desc,m.id limit 100 offset ?',args+(offset,))]
    result['products']=[dict(row) for row in db.execute("""select l.product_id,l.product_name_snapshot name,sum(l.quantity) quantity,sum(l.quantity*l.price_cents) cents from orders o join order_lines l on l.order_id=o.id join (select visit,max(day) d from fuse_money where store=? and kind='REGISTER' group by visit) sale on sale.visit=o.visit_id where o.status='CLOSED' and sale.d between ? and ? and l.status='SERVED' group by l.product_id,l.product_name_snapshot order by cents desc""",args)]
    return result
