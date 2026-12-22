"""Called only after the POS identity, CSRF and device checks."""
import os
import sqb_service as service

def dispatch(path,data,staff,tx,register,can):
    store=staff["session_store_id"]
    op=path.rsplit("/",1)[-1]
    if op in ("routes","set-routes"):
        if not can(staff,"supervise") and not (op=="routes" and can(staff,"cashier")):raise PermissionError("无门店设置权限")
        with tx() as db:
            if op=="set-routes":service.set_route(db,store,data.get("order"))
            return {"order":service.route(db,store),"live":os.environ.get("BSV_SQB_LIVE")=="1" and os.environ.get("BSV_MODE")!="staging"}
    if not can(staff,"cashier") or can(staff,"shared"):raise PermissionError("无收银权限")
    service.active()
    if op=="pending":
        with tx() as db:
            rows=db.execute("SELECT id,cents,state FROM sqb_tx WHERE store=? AND visit=? AND state IN ('PENDING','UNKNOWN')",
                            (store,data.get("visit_id"))).fetchall()
            return {"transactions":[dict(r) for r in rows]}
    pay=service.client(store)
    if op=="start":
        with tx() as db:
            if service.route(db,store)[0]!="SQB":raise ValueError("当前首选为现金")
        return service.start(tx,store,staff,data,pay,register)
    if op=="query":
        return service.resolve(tx,store,data.get("id"),pay,register,staff)
    raise ValueError("未知操作")
