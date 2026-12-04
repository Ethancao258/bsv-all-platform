"""One narrow additive migration and a real PG transactional write/read/rollback check.
No dummy instruction is persisted; sequence may skip one ID.
"""
import os,sys,json,subprocess,shlex
from pathlib import Path
import psycopg
import recipe_desk as app
from psycopg.rows import dict_row
def migrate():
    with psycopg.connect(host="/var/lib/bsv-all-internal-stage/postgres",port=18764,dbname="bsv_all_prod",user="bsvint-postgres") as c,c.cursor() as cur:
        cur.execute("SET LOCAL lock_timeout='3s'")
        cur.execute("SELECT current_database(),obj_description('catalog.recipe_desk_revision'::regclass,'pg_class')")
        if cur.fetchone()!=("bsv_all_prod","BSV recipe desk operating revisions v1"):raise RuntimeError("unexpected DB or table ownership")
        cur.execute("ALTER TABLE catalog.recipe_desk_revision ADD COLUMN IF NOT EXISTS store_notes jsonb NOT NULL DEFAULT '{}'::jsonb")
        cur.execute("SELECT data_type,is_nullable FROM information_schema.columns WHERE table_schema='catalog' AND table_name='recipe_desk_revision' AND column_name='store_notes'")
        if cur.fetchone()!=("jsonb","NO"):raise RuntimeError("unexpected location column")
    print("ADDITIVE_LOCATION_COLUMN_READY")
def verify():
    env=json.load(sys.stdin);os.environ.update(env)
    c=app.conn()
    try:
        with c.cursor() as cur:
            src=app.current(cur);rows=app.get_catalog(cur,src)
            existing=[]
            for item in rows:
                row=app.recipe(cur,src,item["id"])
                if row and app.usable_source(row):existing.append(row)
            if not existing:raise RuntimeError("no actual source recipe")
            row=next((x for x in existing if x["id"].startswith("C")),existing[0])
            old=app.latest(cur,row["id"]);old_id=str(old["revision_id"] if old else 0)
            # Use only actual source text, or the already published real text.
            body=old["instructions"] if old else app.source_text(row)
            notes=(old or {}).get("store_notes") or {}
            rev=app.publish(cur,row["id"],src,row["digest"],old_id,body,notes)
            read=app.latest(cur,row["id"])
            assert read["revision_id"]==rev and read["instructions"]==body.strip() and read["store_notes"]==notes
            c.rollback()
            with c.cursor() as check:
                current=app.latest(check,row["id"])
                assert str(current["revision_id"] if current else 0)==old_id
            print("REAL_PG_WRITE_READ_ROLLBACK_OK",row["id"],"SOURCE_WITH_CONTENT",len(existing),"TOTAL",len(rows))
    finally:c.close()
def root():
    env={}
    for line in Path("/etc/bsv-recipe-desk/service.env").read_text().splitlines():
        key,val=line.split("=",1)
        env[key]=shlex.split(val)[0]
    subprocess.run(["runuser","-u","bsvint-postgres","--",sys.executable,__file__,"migrate"],check=True)
    subprocess.run(["runuser","-u","bsv_recipe_desk","--",sys.executable,__file__,"verify"],input=json.dumps(env),text=True,check=True)
if __name__=="__main__":
    if len(sys.argv)==1:root()
    elif sys.argv[1]=="migrate":migrate()
    elif sys.argv[1]=="verify":verify()
