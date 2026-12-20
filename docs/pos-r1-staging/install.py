"""Transactional isolated release staging. Never writes live BSV services."""
import argparse, hashlib, json, os, re, shutil, tempfile, uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parent
ORDER=['00','01','02','06','04','03','05','07']
def digest(b): return hashlib.sha256(b).hexdigest()
def check(ok,msg):
    if not ok: raise ValueError(msg)
def safe(root,rel):
    p=root/rel
    check(isinstance(rel,str) and rel and not Path(rel).is_absolute() and '..' not in Path(rel).parts and p.resolve().is_relative_to(root.resolve()),'unsafe path')
    return p
def atomic(p,data):
    p.parent.mkdir(parents=True,exist_ok=True)
    fd,n=tempfile.mkstemp(dir=p.parent)
    try:
        with os.fdopen(fd,'wb') as f: f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(n,p)
    finally:
        if os.path.exists(n): os.unlink(n)
def verify():
    m=json.loads((ROOT/'manifest.json').read_text())
    for rel,h in m['files'].items():
        p=safe(ROOT,rel)
        check(p.is_file() and not p.is_symlink() and digest(p.read_bytes())==h,'checksum '+rel)
        if p.suffix=='.py': compile(p.read_bytes(),rel,'exec')
    return m
def main():
    p=argparse.ArgumentParser()
    p.add_argument('action',choices=['verify','stage','rollback'])
    p.add_argument('--root',type=Path)
    a=p.parse_args();m=verify()
    if a.action=='verify': print('VERIFIED',m['package']);return
    check(a.root and a.root.is_absolute(),'absolute --root required')
    root=a.root.resolve()
    check(root not in (Path('/'),Path('/opt'),Path('/root'),Path('/home')) and not any(root.is_relative_to(Path(x)) for x in ['/opt','/etc','/var','/usr','/root']),'use a new isolated directory outside production')
    root.mkdir(parents=True,exist_ok=True)
    marker=root/'.bsv-r1-stage'
    if not marker.exists():
        check(m['package']=='00' and not any(root.iterdir()),'empty staging directory required')
        atomic(marker,b'BSV-R1-ISOLATED-v1')
    check(marker.read_bytes()==b'BSV-R1-ISOLATED-v1','marker')
    import fcntl
    with (root/'.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        state=root/'state.json'
        s=json.loads(state.read_text()) if state.exists() else {'history':[]}
        history=s['history']
        if a.action=='rollback':
            check(history and history[-1]['package']==m['package'],'rollback must match latest package')
            history.pop();atomic(state,json.dumps(s).encode());print('ROLLED_BACK',m['package']);return
        if history and history[-1]['package']==m['package']:
            check(history[-1]['manifest']==digest((ROOT/'manifest.json').read_bytes()),'different package revision')
            print('UNCHANGED',m['package']);return
        check(len(history)<len(ORDER) and ORDER[len(history)]==m['package'],'incorrect sequence')
        versions=root/'versions';versions.mkdir(exist_ok=True)
        dest=versions/uuid.uuid4().hex
        if history: shutil.copytree(versions/history[-1]['version'],dest)
        else: dest.mkdir()
        try:
            for target,source in m['overlay'].items():
                atomic(safe(dest,target),safe(ROOT,source).read_bytes())
            history.append(dict(package=m['package'],version=dest.name,manifest=digest((ROOT/'manifest.json').read_bytes())))
            atomic(state,json.dumps(s,indent=2).encode())
        except BaseException:
            shutil.rmtree(dest,ignore_errors=True);raise
        print('STAGED',m['package'],dest,'PRODUCTION_UNCHANGED')
if __name__=='__main__': main()
