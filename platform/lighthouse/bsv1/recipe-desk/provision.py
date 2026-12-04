"""Run as root via deploy.sh. Uses existing PG owner only for narrow provisioning.
No existing database, account, catalog record or runtime release is overwritten.
"""
import os,sys,json,secrets,stat,subprocess
from pathlib import Path
import psycopg
from psycopg import sql
from recipe_desk import account
ROOT=Path("/etc/bsv-recipe-desk")
ROLE="bsv_recipe_desk"
SOCKET="/var/lib/bsv-all-internal-stage/postgres"
PORT=18764
DB="bsv_all_prod"
FIELDS={
"product":"product_id,name_zh,name_en,category_l1,recipe_text,prep_steps_full,glassware,method,prep_note_extra,allergen,locator_guide,content_review_status,_source_sha256",
"semifinished":"semifinished_id,name_zh,category_l1,recipe_text,prep_steps_full,method,operation_note,material_locator,content_review_status,shelf_life,storage_condition,_source_sha256",
"recipe_step":"recipe_step_id,input_material_id,input_qty,input_unit,recipe_text_step,prep_steps_full_step,output_note_extra,prep_duration_sec,locator_guide_step,output_product_id,output_semifinished_id,_source_sha256,_excel_row",
"material":"material_id,name_zh,_source_sha256",
"active_content":"singleton_id,source_sha256"}
def owner():
    # Only the existing local PG owner is used for provisioning.
    return psycopg.connect(host=SOCKET,port=PORT,dbname=DB,user="bsvint-postgres")
def create():
    # Executed by PG owner with a secret supplied via private stdin, not argv.
    cfg=json.load(sys.stdin)
    with owner() as c,c.cursor() as cur:
        cur.execute("SELECT current_database(), current_setting('server_version_num')::int/10000")
        if cur.fetchone()!=(DB,17):raise RuntimeError("wrong central database")
        cur.execute("SELECT to_regclass('catalog.active_content'),to_regclass('catalog.product'),to_regclass('catalog.recipe_step')")
        if not all(cur.fetchone()):raise RuntimeError("catalog missing")
        cur.execute("SELECT source_sha256 FROM catalog.active_content WHERE singleton_id=1")
        if not cur.fetchone():raise RuntimeError("no active master")
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname=%s",(ROLE,))
        if cur.fetchone():
            # Do not take over an unknown pre-existing database role.
            cur.execute("SELECT shobj_description(oid,'pg_authid') FROM pg_roles WHERE rolname=%s",(ROLE,))
            if cur.fetchone()[0]!="BSV recipe desk scoped role v1":raise RuntimeError("role conflict")
            cur.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(ROLE),sql.Literal(cfg["db_password"])))
        else:
            cur.execute(sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION PASSWORD {}").format(sql.Identifier(ROLE),sql.Literal(cfg["db_password"])))
            cur.execute(sql.SQL("COMMENT ON ROLE {} IS 'BSV recipe desk scoped role v1'").format(sql.Identifier(ROLE)))
        cur.execute("SELECT to_regclass('catalog.recipe_desk_revision')")
        if cur.fetchone()[0]:
            cur.execute("SELECT obj_description('catalog.recipe_desk_revision'::regclass,'pg_class')")
            if cur.fetchone()[0]!="BSV recipe desk operating revisions v1":raise RuntimeError("existing table ownership not established")
        cur.execute("""CREATE TABLE IF NOT EXISTS catalog.recipe_desk_revision(
            revision_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            product_id text NOT NULL CHECK(product_id ~ '^[CP][0-9]{6}$'),
            source_sha256 char(64) NOT NULL,
            source_digest char(64) NOT NULL,
            instructions text NOT NULL CHECK(length(instructions) BETWEEN 1 AND 24000),
            published_by text NOT NULL CHECK(published_by='recipe-admin'),
            published_at timestamptz NOT NULL DEFAULT now()
        )""")
        cur.execute("COMMENT ON TABLE catalog.recipe_desk_revision IS 'BSV recipe desk operating revisions v1'")
        cur.execute("CREATE INDEX IF NOT EXISTS recipe_desk_product_revision ON catalog.recipe_desk_revision(product_id,revision_id DESC)")
        cur.execute("REVOKE ALL ON catalog.recipe_desk_revision FROM PUBLIC")
        cur.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(DB),sql.Identifier(ROLE)))
        cur.execute(sql.SQL("GRANT USAGE ON SCHEMA catalog TO {}").format(sql.Identifier(ROLE)))
        for table,fields in FIELDS.items():
            cur.execute(sql.SQL("GRANT SELECT ({}) ON catalog.{} TO {}").format(sql.SQL(",").join(map(sql.Identifier,fields.split(","))),sql.Identifier(table),sql.Identifier(ROLE)))
        cur.execute(sql.SQL("GRANT SELECT,INSERT ON catalog.recipe_desk_revision TO {}").format(sql.Identifier(ROLE)))
        cur.execute(sql.SQL("GRANT USAGE,SELECT ON SEQUENCE catalog.recipe_desk_revision_revision_id_seq TO {}").format(sql.Identifier(ROLE)))
def write_private(path,data):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w") as f:f.write(data)
    os.chmod(path,0o600)
def root():
    ROOT.mkdir(mode=0o700,exist_ok=True)
    os.chmod(ROOT,0o700)
    p=ROOT/"credentials.json"
    if p.exists():cfg=json.loads(p.read_text())
    else:
        cfg={"reader_username":"reviewer1","reader_password":secrets.token_urlsafe(20),"admin_username":"recipe-admin","admin_password":secrets.token_urlsafe(24),"db_password":secrets.token_urlsafe(32),"csrf":secrets.token_hex(32)}
        write_private(p,json.dumps(cfg))
    subprocess.run(["runuser","-u","bsvint-postgres","--",sys.executable,__file__,"pg"],input=json.dumps(cfg),text=True,check=True,stdout=subprocess.DEVNULL)
    dsn=None
    for host in (SOCKET,"127.0.0.1"):
        candidate=psycopg.conninfo.make_conninfo(host=host,port=PORT,dbname=DB,user=ROLE,password=cfg["db_password"])
        proc=subprocess.run(["runuser","-u","bsv_recipe_desk","--",sys.executable,__file__,"probe"],input=candidate,text=True,capture_output=True)
        if proc.returncode==0:dsn=candidate;break
        if "PERMISSION_INVARIANT" in proc.stdout:raise RuntimeError("unexpected broad DB permission")
    if not dsn:raise RuntimeError("scoped service account cannot connect; do not change PG HBA blindly")
    ac={"read":account(cfg["reader_username"],cfg["reader_password"]),"admin":account(cfg["admin_username"],cfg["admin_password"])}
    def quote(s):return '"'+s.replace("\\","\\\\").replace('"','\\"')+'"'
    write_private(ROOT/"service.env","BSV_RECIPE_DSN="+quote(dsn)+"\nBSV_RECIPE_ACCOUNTS="+quote(json.dumps(ac,separators=(",",":")))+"\nBSV_RECIPE_CSRF="+quote(cfg["csrf"])+"\n")
    print("RECIPE_DB_READY (credentials stored locally, not printed)")
def probe():
    try:
        with psycopg.connect(sys.stdin.read(),connect_timeout=3) as c,c.cursor() as cur:
            cur.execute("SELECT current_database(),current_user")
            if cur.fetchone()!=(DB,ROLE):raise RuntimeError("wrong role")
            cur.execute("SELECT count(*) FROM catalog.active_content")
            cur.execute("SELECT has_column_privilege(current_user,'catalog.material','purchase_price_raw','SELECT'),has_table_privilege(current_user,'catalog.product','UPDATE'),has_table_privilege(current_user,'catalog.recipe_desk_revision','DELETE'),has_table_privilege(current_user,'catalog.recipe_desk_revision','UPDATE')")
            if any(cur.fetchone()):raise RuntimeError("unexpected broad DB permission")
    except RuntimeError:
        print("PERMISSION_INVARIANT");raise
if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="pg":create()
    elif len(sys.argv)>1 and sys.argv[1]=="probe":probe()
    else:root()
