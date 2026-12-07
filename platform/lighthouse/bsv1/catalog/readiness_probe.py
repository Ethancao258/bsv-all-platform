"""Run as actual identity service user, using only private temporary copies."""
import hashlib,json,os,sys,tempfile
from pathlib import Path
LIVE=Path("/opt/bsv-all-internal-stage/current/src").resolve()
sys.path[:0]=[str(LIVE),str(LIVE/"services/api/bsv1"),str(LIVE/"services/api")]
from bsv_hq_ids import history_ids,PAT
from services.api.identity.hq_catalog_api import active_source,rows_for
from bsv_catalog_workbook_preview import _formula_index
from bsv_hq_workbook_package import patch_workbook
from bsv_hq_candidate import verify_draft_change

def main():
    src,digest=active_source()
    rows=rows_for(src)
    active={row["id"] for group in rows.values() for row in group if PAT.fullmatch(row["id"])}
    historic=history_ids()
    root=Path(os.environ["BSV_IMPORT_ROOT"])/"hq-catalog-drafts"
    # Do not scan unrelated files. Read known managed version archives and ledger.
    archives={}
    for folder in (Path(os.environ["BSV_CATALOG_DIR"])/"versions",root):
        for path in sorted(folder.glob("*.xlsx")):
            if path.is_symlink() or not path.is_file():raise RuntimeError("ARCHIVE_NOT_REGULAR")
            sha=hashlib.sha256(path.read_bytes()).hexdigest()
            if path.stem!=sha:raise RuntimeError("ARCHIVE_HASH_MISMATCH")
            if sha not in archives:
                archives[sha]=sorted({x["id"] for group in rows_for(path).values() for x in group if PAT.fullmatch(x["id"])})
    reserved=set()
    ledger=root/"permanent-id-reservations.jsonl"
    if ledger.exists():
        if ledger.is_symlink() or ledger.stat().st_mode&0o077:raise RuntimeError("LEDGER_NOT_PRIVATE")
        for line in ledger.read_text().splitlines():
            i=json.loads(line)["id"]
            if not PAT.fullmatch(i):raise RuntimeError("LEDGER_INVALID")
            reserved.add(i)
    used=active|historic|reserved|{i for ids in archives.values() for i in ids}
    evidence={"active_sha256":digest,"active_counts":{k[0]:len(v) for k,v in rows.items()},
        "database_history_count":len(historic),"archive_sha256":sorted(archives),"reservation_count":len(reserved),
        "observed_ids":sorted(used),"history_complete":False,
        "next_candidates":{p:p+str(max([0]+[int(i[1:]) for i in used if i.startswith(p)])+1).zfill(6) for p in "CPMKRQ"}}
    if sys.argv[1]=="inventory":
        print(json.dumps(evidence,ensure_ascii=False));return
    if sys.argv[1]!="calculate":raise RuntimeError("MODE_INVALID")
    # Test a real create-shaped mutation on a private copy only, never allocate a real ID.
    temp_id=evidence["next_candidates"]["C"]
    d={"kind":"create","domain":"C","record_id":temp_id,"fields":{"商品名称":"隔离验证-绝不发布"}}
    before=_formula_index(src)
    with tempfile.TemporaryDirectory(prefix="bsv-catalog-calc-probe-") as td:
        candidate=Path(td)/"candidate.xlsx"
        patch_workbook(src,d,candidate)
        verify_draft_change(d,src,candidate)
        assert before==_formula_index(candidate)
        assert hashlib.sha256(src.read_bytes()).hexdigest()==digest
    print(json.dumps({"result":"REAL_WORKBOOK_CREATE_COPY_AND_FORMULA_GUARD_OK","formula_count":len(before),"source_unchanged":True,"published":False}))
if __name__=="__main__":main()
