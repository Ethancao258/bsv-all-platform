"""Read-only asset manifest for the existing production backup/restore job.
Run on a quiesced snapshot or under the existing sole publisher/backup lock.
Not a scheduler, database, backup archive, or deletion tool.
"""
import argparse
import hashlib
import json
import os
import re
import stat
from pathlib import Path

def file_fact(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as stream:
        start=os.fstat(stream.fileno())
        if not stat.S_ISREG(start.st_mode):raise ValueError("not a regular file")
        digest=hashlib.sha256()
        size=0
        for block in iter(lambda:stream.read(1024*1024),b""):
            digest.update(block);size+=len(block)
        end=os.fstat(stream.fileno())
        if (start.st_size,start.st_mtime_ns,start.st_ino)!=(end.st_size,end.st_mtime_ns,end.st_ino) or size!=start.st_size:
            raise ValueError("asset changed while hashing")
        return {"size":size,"sha256":digest.hexdigest()}

def inventory(root,staged=False):
    root=Path(root)
    if not root.is_absolute() or root.resolve()!=root or not root.is_dir():raise ValueError("actual absolute asset root required")
    result={}
    paths=root.glob("upm-*.jpg") if staged else root.rglob("*")
    for path in sorted(paths):
        if path.is_symlink():raise ValueError("unexpected symbolic link")
        if path.is_dir():continue
        if not path.is_file():raise ValueError("unexpected non-file")
        relative=path.relative_to(root).as_posix()
        result[relative]=file_fact(path)
        m=re.fullmatch(r"upm-([a-f0-9]{64})\.jpg",path.name)
        if m and m.group(1)!=result[relative]["sha256"]:raise ValueError("managed image hash mismatch")
    return result

def manifest(media,drafts,public=None):
    roots={"persistent":Path(media),"staged":Path(drafts)}
    if public is not None:roots["public"]=Path(public)
    actual={k:v.resolve() for k,v in roots.items()}
    for k,p in actual.items():
        if any(q==p or q in p.parents or p in q.parents for j,q in actual.items() if j!=k):
            raise ValueError("asset roots must be distinct")
    return {"schema":"bsv.product-media.backup.v1","files":{k:inventory(p,k=="staged") for k,p in roots.items()}}

def verify(expected,actual):
    if expected.get("schema")!=actual.get("schema") or set(expected.get("files",{}))!=set(actual.get("files",{})):
        raise ValueError("backup manifest scope mismatch")
    for kind,files in expected["files"].items():
        if files!=actual["files"][kind]:raise ValueError("restore asset mismatch: "+kind)
    return {"status":"ASSET_BYTES_VERIFIED","files":sum(len(v) for v in actual["files"].values())}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--media-root",type=Path,required=True);p.add_argument("--draft-root",type=Path,required=True)
    p.add_argument("--public-root",type=Path);p.add_argument("--verify",type=Path)
    a=p.parse_args()
    current=manifest(a.media_root,a.draft_root,a.public_root)
    result=verify(json.loads(a.verify.read_text(encoding="utf-8")),current) if a.verify else current
    print(json.dumps(result,ensure_ascii=False,sort_keys=True))
if __name__=="__main__":main()
