"""Read-only R537 install preflight. Does not create files, stop services or mutate policy."""
import fcntl,importlib.util,json,os,sys
from pathlib import Path
sys.dont_write_bytecode=True
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import engine as e

def pg_disposition(pg,foundation):
    if not foundation:e.need(pg=='MATCH','PG_'+pg)
    return [] if pg=='MATCH' else ['PG_'+pg]

def main():
    e.need(os.geteuid()==0 and sys.argv[1:]==['--preflight'],'root --preflight required')
    live=e.LIVE.resolve(strict=True)
    e.need(e.LIVE==Path('/opt/bsv-all-internal-stage/current/src') and live.is_relative_to(Path('/opt/bsv-all-internal-stage').resolve()) and live.name=='src','release path changed')
    e.trusted(e.LOCK,True)
    with e.LOCK.open('r') as lock:
        fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
        if e.STATE.exists():
            e.need(not list(e.STATE.glob('r536-*/backup/pending.json')),'pending interrupted transaction; recovery required')
            e.need(not list(e.STATE.glob('r536-approval-*/pending.json')),'pending policy transaction; manual reconciliation required')
        e.idle()
        raw=e.trusted(e.MAN,True);m=json.loads(raw);e.need(e.digest(m['files'])==m['code_digest'],'manifest corrupt')
        e.need(m['code_digest']==e.SPEC['request']['base_digest'],'unknown baseline')
        e.manifest(live)
        expected={k:e.SPEC['registered_drift'].get(k,h) for k,h in m['files'].items()};expected.update(e.SPEC['before_files'])
        for rel,h in expected.items():e.need(e.sha(e.trusted(e.safe(live,rel)))==h,'preimage '+rel)
        changes={k:e.trusted(e.safe(ROOT/'payload',k)) for k in e.SPEC['changed_files']}
        for rel,b in changes.items():
            if rel.endswith('.py'):compile(b,rel,'exec')
        spec=importlib.util.spec_from_file_location('r3prepare',ROOT/'vendor/r3/prepare.py');r3=importlib.util.module_from_spec(spec);spec.loader.exec_module(r3)
        flags=e.inspect_runtime(r3,live);info=e.dbcheck()
        e.gate(info)
        e.need(not flags,'runtime flags '+','.join(flags))
        pg=e.pgcheck(info)
        deferred=pg_disposition(pg,e.foundation())
        e.release_authorized(m,changes)
        e.health()
        print('\033[32m[R537-PREFLIGHT-OK]\033[0m',flush=True)
        if deferred:print('\033[33m[DEFERRED-L2] '+','.join(deferred)+'\033[0m',flush=True)
        print(json.dumps({'status':'R537_PREFLIGHT_OK','base_digest':e.SPEC['request']['base_digest'],'target_digest':e.SPEC['request']['target_digest'],'changes_digest':e.SPEC['request']['changes_digest'],'scope':e.SPEC['request']['scope'],'git_sha':e.SPEC['request']['git_sha'],'database_integrity':'ok','open_visits':info['open_visits'],'map_status':info['map_status'],'approval':'MATCH','deferred_L2':deferred,'writes_performed':False},ensure_ascii=False),flush=True)
if __name__=='__main__':
    try:main()
    except Exception as ex:
        print('\033[31m[PREFLIGHT-BLOCKED]\033[0m',flush=True)
        print(json.dumps({'status':'PREFLIGHT_BLOCKED','reason':type(ex).__name__+': '+str(ex)[:300],'writes_performed':False},ensure_ascii=False),flush=True);sys.exit(2)
