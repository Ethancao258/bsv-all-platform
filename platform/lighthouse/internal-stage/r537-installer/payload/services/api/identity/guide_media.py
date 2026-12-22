"""Read-only, independently approved guide images. No browser-supplied file paths."""
from pathlib import Path
from urllib.parse import urlencode
import hashlib,json,os,re,stat
ROOT=Path('/var/lib/bsv-all/media')
DIRS={'recipe':'recipes','product':'products'}
MIMES={'.jpg':'image/jpeg','.jpeg':'image/jpeg','.png':'image/png','.webp':'image/webp'}
MAX=5*1024*1024
def trusted(path,uid):
    st=path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=uid or st.st_mode&0o022:raise PermissionError('untrusted file')
    return st
def index(root=ROOT,uid=0):
    if not root.exists():return []
    st=root.lstat()
    if root.resolve()!=root or not stat.S_ISDIR(st.st_mode) or st.st_uid!=uid or st.st_mode&0o022:
        raise PermissionError('untrusted media directory')
    p=root/'guide-index.json'
    try:
        st=trusted(p,uid)
        if st.st_size>8*1024*1024:raise ValueError('index size')
        fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW)
        with os.fdopen(fd,'rb') as f:
            info=os.fstat(f.fileno())
            if info.st_uid!=uid or info.st_mode&0o022:raise PermissionError('untrusted index')
            data=json.loads(f.read(8*1024*1024+1))
        if data.get('schema')!='bsv.guide-media.v1' or not isinstance(data.get('entries'),list):raise ValueError('index schema')
        return data['entries']
    except FileNotFoundError:return []
def record(legal,store,product,revision,kind,root=ROOT,uid=0):
    if kind not in DIRS or not re.fullmatch(r'[CPK]\d{6}',product):return None
    key=(legal,store,product,revision,kind)
    rows=[r for r in index(root,uid) if isinstance(r,dict) and
          tuple(r.get(k) for k in ('legal_entity_id','store_id','product_id','revision','kind'))==key]
    if len(rows)!=1:return None
    r=rows[0];name=r.get('filename','');h=r.get('sha256','')
    if not r.get('approval_ref') or r.get('approved') is not True or not isinstance(name,str) or not name or Path(name).name!=name or '\\' in name or Path(name).suffix.lower() not in MIMES or not re.fullmatch(r'[0-9a-f]{64}',h):return None
    folder=root/DIRS[kind]
    try:
        st=folder.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid!=uid or st.st_mode&0o022:return None
    except FileNotFoundError:return None
    p=folder/name
    if p.resolve()!=p:return None
    try:
        st=trusted(p,uid)
        if not 0<st.st_size<=MAX:return None
    except FileNotFoundError:return None
    return p,h,MIMES[p.suffix.lower()]
def read(legal,store,product,revision,kind,root=ROOT,uid=0):
    item=record(legal,store,product,revision,kind,root,uid)
    if not item:raise FileNotFoundError('no approved media')
    p,h,mime=item
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=uid or st.st_mode&0o022:raise PermissionError('untrusted media')
        b=f.read(MAX+1)
    magic=(mime=='image/jpeg' and b.startswith(b'\xff\xd8\xff') or mime=='image/png' and b.startswith(b'\x89PNG\r\n\x1a\n') or mime=='image/webp' and b[:4]==b'RIFF' and b[8:12]==b'WEBP')
    if not magic or len(b)>MAX or hashlib.sha256(b).hexdigest()!=h:raise ValueError('media integrity')
    return b,mime
def links(legal,store,product,revision):
    result={}
    for kind in DIRS:
        try:found=record(legal,store,product,revision,kind)
        except (OSError,ValueError,TypeError):found=None
        if found:
            query=urlencode(dict(legal_entity_id=legal,store_id=store,product_id=product,kind=kind))
            result[kind]=dict(approved=True,url='/api/v1/knowledge/photo?'+query)
    return result
