"""Read-only approved media resolver. Caller must authorize store and revision first.
Index is supplied by the trusted publishing service, never by a browser.
"""
import hashlib,re,stat
from pathlib import Path
ID=re.compile(r'[CPK][0-9]{6}\Z')
HASH=re.compile(r'[0-9a-f]{64}\Z')
KINDS={'product':'products','recipe':'recipes'}
MAX=5*1024*1024

def resolve(root, product_id, kind, revision, record):
    if not ID.fullmatch(product_id) or kind not in KINDS or not revision:
        raise ValueError('invalid media reference')
    if not record or record.get('approved') is not True or record.get('revision')!=revision:
        raise PermissionError('media not approved for revision')
    h=record.get('sha256','')
    if not HASH.fullmatch(h):raise ValueError('invalid digest')
    root=Path(root).resolve(strict=True)
    path=root/KINDS[kind]/(h+'.jpg')
    if path.resolve()!=path or not path.is_file():raise FileNotFoundError('media unavailable')
    with path.open('rb') as f:
        if not stat.S_ISREG(__import__('os').fstat(f.fileno()).st_mode):raise ValueError('not regular')
        data=f.read(MAX+1)
    if not 0<len(data)<=MAX or not data.startswith(b'\xff\xd8\xff') or hashlib.sha256(data).hexdigest()!=h:
        raise ValueError('media integrity')
    return data,'image/jpeg'

def delta(old, new):
    """Manifest entries keyed by permanent ID and kind; no image bytes transferred."""
    return { 'changed':sorted(k for k,v in new.items() if old.get(k)!=v),
             'removed':sorted(set(old)-set(new)) }
