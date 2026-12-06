"""Add append-only server drafts. Never modify or delete published versions."""
import psycopg
with psycopg.connect(host="/var/lib/bsv-all-internal-stage/postgres",port=18764,dbname="bsv_all_prod",user="bsvint-postgres") as c,c.cursor() as cur:
    cur.execute("SET LOCAL lock_timeout='3s'")
    cur.execute("SELECT current_database(),obj_description('catalog.recipe_desk_revision'::regclass,'pg_class')")
    assert cur.fetchone()==("bsv_all_prod","BSV recipe desk operating revisions v1")
    cur.execute("SELECT to_regclass('catalog.recipe_desk_draft_snapshot')")
    if cur.fetchone()[0]:
        cur.execute("SELECT obj_description('catalog.recipe_desk_draft_snapshot'::regclass,'pg_class')")
        assert cur.fetchone()[0]=="BSV append-only recipe input snapshots v1"
    cur.execute("""CREATE TABLE IF NOT EXISTS catalog.recipe_desk_draft_snapshot(
        draft_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        product_id text NOT NULL CHECK(product_id ~ '^[CP][0-9]{6}$'),
        source_sha256 char(64) NOT NULL, source_digest char(64) NOT NULL,
        base_revision bigint NOT NULL CHECK(base_revision>=0),
        instructions text NOT NULL CHECK(length(instructions)<=24000),
        store_notes jsonb NOT NULL CHECK(jsonb_typeof(store_notes)='object'),
        actor text NOT NULL CHECK(actor IN ('local:reviewer1','local:recipe-admin')),
        saved_at timestamptz NOT NULL DEFAULT now())""")
    cur.execute("COMMENT ON TABLE catalog.recipe_desk_draft_snapshot IS 'BSV append-only recipe input snapshots v1'")
    cur.execute("CREATE INDEX IF NOT EXISTS recipe_desk_draft_product ON catalog.recipe_desk_draft_snapshot(product_id,draft_id DESC)")
    cur.execute("REVOKE ALL ON catalog.recipe_desk_draft_snapshot FROM PUBLIC")
    cur.execute("GRANT SELECT,INSERT ON catalog.recipe_desk_draft_snapshot TO bsv_recipe_desk")
    cur.execute("GRANT USAGE,SELECT ON SEQUENCE catalog.recipe_desk_draft_snapshot_draft_id_seq TO bsv_recipe_desk")
    cur.execute("SELECT has_table_privilege('bsv_recipe_desk','catalog.recipe_desk_draft_snapshot','UPDATE'),has_table_privilege('bsv_recipe_desk','catalog.recipe_desk_draft_snapshot','DELETE')")
    assert cur.fetchone()==(False,False)
print("DRAFT_SNAPSHOT_TABLE_READY")
