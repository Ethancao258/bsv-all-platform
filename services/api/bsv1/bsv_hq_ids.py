"""Permanent-ID reservations, not another business master."""
import fcntl,json,os,re,stat
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from bsv_hq_workbook_package import MAIN
from bsv_catalog_repository import PostgresCatalogReadRepository
from services.api.shared.data_contracts import resolve_database
PAT=re.compile(r"[CPMKRQ]\d{6}")

def repository():
    dsn=os.getenv("BSV_HQ_CATALOG_READ_DB_URL","").strip()
    if resolve_database(module="pos",environ={"BSV_DB_URL":dsn})["kind"]!="central":
        raise ValueError("未配置登记目录连接")
    dsn=dsn.replace("postgresql+psycopg://","postgresql://",1)
    parsed=urlsplit(dsn)
    if parsed.hostname not in {"127.0.0.1","localhost","::1"} or set(parse_qs(parsed.query))-{"sslmode","connect_timeout","application_name"}:
        raise ValueError("目录连接参数异常")
    return PostgresCatalogReadRepository(dsn=dsn)

def history_ids():
    with repository()._connection() as conn,conn.cursor() as cur:
        cur.execute("SELECT DISTINCT record_id FROM audit.source_record_staff WHERE entity_table = ANY(%s)",([MAIN[p] for p in "CPMKRQ"],))
        return {str(row[0]) for row in cur.fetchall() if PAT.fullmatch(str(row[0]))}

def verified_legacy_ids(root):
    if os.getenv("BSV_HQ_CATALOG_ID_HISTORY_VERIFIED")!="1":raise ValueError("历史ID未核验")
    legacy=root/"verified-legacy-ids.json"
    if not legacy.is_file() or legacy.is_symlink() or legacy.stat().st_mode&0o077:
        raise ValueError("缺少私有历史永久ID清单")
    info=json.loads(legacy.read_text(encoding="utf-8"))
    if info.get("status")!="HISTORY_RECONCILED" or not info.get("evidence_ref") or not isinstance(info.get("ids"),list):
        raise ValueError("历史清单未经核验")
    if any(not isinstance(x,str) or not PAT.fullmatch(x) for x in info["ids"]):
        raise ValueError("历史ID格式异常")
    return set(info["ids"])

# Explicit owner-approved NEW namespace, not a claim that legacy history is complete.
RANGE_POLICY=Path("/etc/bsv-catalog-id-range.json")
RETIRED_PROBE_IDS={"C900001","P900001"}  # observed reserved then removed on 2026-12-07; never issue again
def parse_range_policy(info):
    if (info.get("status")!="APPROVED_NEW_ID_RANGE" or info.get("legal_entity")!="BSV_ALL"
        or info.get("start")!=900001 or info.get("end")!=999999
        or info.get("domains")!="CPMKRQ" or not isinstance(info.get("approval_ref"),str)
        or not info["approval_ref"].strip() or info.get("legacy_history_complete") is not False):
        raise ValueError("独立编号号段未经明确批准")
    return (900001,999999)
def range_policy():
    try:st=RANGE_POLICY.lstat()
    except FileNotFoundError:return None
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=0 or st.st_mode&0o022:
        raise ValueError("编号策略必须由root管理")
    parent=RANGE_POLICY.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid!=0 or parent.st_mode&0o022:
        raise ValueError("编号策略目录不可信")
    return parse_range_policy(json.loads(RANGE_POLICY.read_text(encoding="utf-8")))
def allocation_mode(root):
    segment=range_policy()
    # If an attestation exists or is asserted, validate it; do not silently ignore corrupt evidence.
    legacy_file=root/"verified-legacy-ids.json"
    if os.getenv("BSV_HQ_CATALOG_ID_HISTORY_VERIFIED")=="1" or legacy_file.exists() or legacy_file.is_symlink():
        legacy=verified_legacy_ids(root)
    elif segment is not None:legacy=set()
    else:legacy=verified_legacy_ids(root)
    return segment,legacy
def allocation_readiness(root):
    segment,_=allocation_mode(root)
    return "OWNER_APPROVED_NEW_RANGE" if segment else "HISTORY_RECONCILED"
def allocate(root,prefix,actor,active_ids,requested=None,history=None):
    segment,legacy=allocation_mode(root)
    # Explicit external IDs still require the original full historical attestation.
    if requested is not None:legacy=verified_legacy_ids(root)
    used=(history_ids() if history is None else set(history))|legacy|set(active_ids)|(RETIRED_PROBE_IDS if segment else set())
    fd=os.open(root/"permanent-id-reservations.jsonl",os.O_CREAT|os.O_RDWR|os.O_APPEND|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"a+",encoding="utf-8") as f:
        fcntl.flock(f,fcntl.LOCK_EX);f.seek(0)
        for line in f:
            v=json.loads(line)["id"]
            if not PAT.fullmatch(v):raise ValueError("永久ID账本损坏")
            used.add(v)
        if requested is None:
            if prefix not in tuple("CPMKRQ"):raise ValueError("固定ID域错误")
            lo,hi=segment or (1,999999)
            n=max([lo-1]+[int(v[1:]) for v in used if v.startswith(prefix) and lo<=int(v[1:])<=hi])+1
            if n>hi:raise ValueError("永久ID号段耗尽")
            values=[f"{prefix}{n:06}"]
        else:
            values=list(requested)
            if segment and any(PAT.fullmatch(v) and segment[0]<=int(v[1:])<=segment[1] for v in values):
                raise ValueError("系统专用编号号段不得由外部导入分配")
            if len(values)!=len(set(values)) or any(not PAT.fullmatch(v) or v in used for v in values):
                raise ValueError("上传包含非法或历史已用永久ID")
        for v in values:f.write(json.dumps({"id":v,"reserved_by":actor})+"\n")
        f.flush();os.fsync(f.fileno())
        return values
