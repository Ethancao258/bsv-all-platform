"""Test real PG snapshot insertion and readback with rollback, no dummy data persisted."""
import os,json,sys
from pathlib import Path
import recipe_desk as a
if len(sys.argv)==1:
    import subprocess
    pid=subprocess.check_output(["systemctl","show","-p","MainPID","--value","bsv-recipe-desk.service"],text=True).strip()
    env=dict(x.split(b"=",1) for x in Path("/proc/"+pid+"/environ").read_bytes().split(b"\0") if b"=" in x)
    subprocess.run(["runuser","-u","bsv_recipe_desk","--",sys.executable,__file__,"probe"],input=json.dumps({"BSV_RECIPE_DSN":env[b"BSV_RECIPE_DSN"].decode()}),text=True,check=True)
else:
    os.environ.update(json.load(sys.stdin))
    with a.conn() as c,c.cursor() as cur:
        source=a.current(cur);ref=a.get_catalog(cur,source)[0]["id"];row=a.recipe(cur,source,ref)
        old=a.latest(cur,ref)
        draft=a.save_snapshot(cur,ref,source,row["digest"],str(old["revision_id"] if old else 0),a.source_text(row),{},"local:reviewer1")
        read=next(x for x in a.drafts(cur,ref) if x["draft_id"]==draft)
        assert read["instructions"]==a.source_text(row) and read["actor"]=="local:reviewer1"
        c.rollback()
        assert all(x["draft_id"]!=draft for x in a.drafts(cur,ref))
    print("REAL_PG_DRAFT_INSERT_READ_ROLLBACK_OK")
