"""Actual HTTPS read-only smoke; never publish synthetic recipes into central DB."""
import json,base64,time,re
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from urllib.parse import urlencode
cfg=json.loads(Path("/etc/bsv-recipe-desk/credentials.json").read_text())
origin="https://admin.bsvm.cn/recipes/"
def get(path="",mode=None):
    headers={}
    if mode:
        cred=cfg[mode+"_username"]+":"+cfg[mode+"_password"]
        headers["Authorization"]="Basic "+base64.b64encode(cred.encode()).decode()
    try:
        with urlopen(Request(origin+path,headers=headers),timeout=15) as r:return r.status,r.read().decode()
    except HTTPError as e:return e.code,""
for _ in range(8):
    code,body=get("?kind=all","reader")
    if code==200:break
    time.sleep(1)
assert code==200 and "查找酒品怎么做" in body,(code,"staff list")
assert get()[0]==401
assert get("manage/","reader")[0]==401
assert get("manage/","admin")[0]==200
ids=list(dict.fromkeys(re.findall(r"id=([CP][0-9]{6})",body)))
assert ids,"no actual central catalog items"
assert any(x.startswith("C") for x in ids) and any(x.startswith("P") for x in ids)
# All master records are checked, not only the first item.
from concurrent.futures import ThreadPoolExecutor
def inspect(ref):
    code,detail=get("?"+urlencode({"id":ref,"store":"BSVM"}),"reader")
    return ref,code,ref in detail,"原资料缺少可执行制作内容" in detail,"已发布营业制作说明" in detail
with ThreadPoolExecutor(max_workers=3) as pool:results=list(pool.map(inspect,ids))
bad=[x[:2] for x in results if x[1]!=200 or not x[2]]
assert not bad,("DETAIL_FAILURE",bad)
print("ALL_DETAIL_OK",len(results),"MISSING_SOURCE_IDS",[x[0] for x in results if x[3]],"PUBLISHED",sum(x[4] for x in results))
for store in ("BSVM","BSVS","BSVT","BSVF"):
    code,detail=get("?"+urlencode({"id":ids[0],"store":store}),"reader")
    assert code==200 and ids[0] in detail,(store,code)
code,admin=get("manage/?"+urlencode({"id":ids[0]}),"admin")
assert code==200 and "保存并发布到四店" in admin and all("location_"+k in admin for k in ("BSVM","BSVS","BSVT","BSVF"))
print("HTTPS_STAFF_FOUR_STORES_OK, ADMIN_EDIT_FORM_OK, PRIVILEGE_SEPARATION_OK, ACTUAL_CATALOG_COUNT",len(set(ids)))
print("Actual manager confirmation/publish/readback still required; no synthetic production write performed.")
