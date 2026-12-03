"""Apply recovered knowledge migrations to the already registered PG17 catalog.

The caller is the existing controlled C deployment, not the HTTP process.
Every DDL and its exact source checksum share a single transaction.
"""
import argparse
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
DIR=ROOT/"platform/lighthouse/bsv1/catalog/knowledge_migrations"
MIGRATIONS=(
 ("knowledge_001",DIR/"001_knowledge.sql",("catalog.knowledge_recipe_revision","catalog.knowledge_recipe_head","catalog.knowledge_location_revision","catalog.knowledge_location_head","catalog.knowledge_premix_readiness","catalog.knowledge_location_observation")),
 ("knowledge_002",DIR/"002_knowledge_roles.sql",("audit.knowledge_activation_event",)),
)

def migrate_knowledge(conn, *, apply=False):
    from bsv_catalog_live import require_live_layout
    require_live_layout(conn)
    conn.commit()
    result=[]
    with conn.transaction(),conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtextextended('bsv-knowledge-schema',0))")
        for version,path,relations in MIGRATIONS:
            raw=path.read_bytes()
            checksum=hashlib.sha256(raw).hexdigest()
            cur.execute("SELECT checksum FROM bsv_isolated_migration.applied WHERE version=%s",(version,))
            row=cur.fetchone()
            cur.execute("SELECT to_regclass(x) IS NOT NULL FROM unnest(%s::text[]) AS x",(list(relations),))
            existing=[x[0] for x in cur.fetchall()]
            if row:
                if row[0].strip()!=checksum or not all(existing):raise RuntimeError("knowledge migration checksum or relation mismatch: "+version)
                result.append({"version":version,"status":"ALREADY_APPLIED","sha256":checksum})
                continue
            if any(existing):raise RuntimeError("unregistered existing knowledge relation: "+version)
            if apply:
                # The original 001 bytes are kept intact. Strip only its outer
                # transaction commands so DDL and ledger commit atomically.
                lines=raw.decode("utf-8").splitlines()
                if sum(x.strip()=="BEGIN;" for x in lines)!=1 or sum(x.strip()=="COMMIT;" for x in lines)!=1:
                    raise RuntimeError("unexpected migration envelope")
                sql="\n".join(x for x in lines if x.strip() not in {"BEGIN;","COMMIT;"})
                cur.execute(sql,prepare=False)
                cur.execute("INSERT INTO bsv_isolated_migration.applied(version,checksum) VALUES(%s,%s)",(version,checksum))
            result.append({"version":version,"status":"APPLIED" if apply else "PENDING","sha256":checksum})
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--policy",type=Path,required=True)
    p.add_argument("--apply",action="store_true")
    args=p.parse_args()
    from bsv_hq_release_worker import policy
    from bsv_catalog_import import _connect
    from bsv_catalog_live import live_enabled
    policy(args.policy)
    if not live_enabled():raise PermissionError("registered production policy required")
    with _connect() as conn:
        print(json.dumps({"knowledge_migrations":migrate_knowledge(conn,apply=args.apply)},ensure_ascii=False))
    return 0
if __name__=="__main__":raise SystemExit(main())
