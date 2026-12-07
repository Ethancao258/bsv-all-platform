"""Product media admission for the existing HQ catalog workflow, not a new master.
Disabled until actual persistent root and approved image decoder/scanner are provisioned.
Only replacements of already image-approved C products; first image review is separate.
"""
import base64
import binascii
import hashlib
import io
import os
import re
import stat
import subprocess
import tempfile
from pathlib import Path
MAX_UPLOAD=2800000
MAX_IMAGE=5*1024*1024
MAX_STAGE=128*1024*1024
APPROVED={"已批准","已核准","审核通过"}
DIGEST=re.compile(r"[0-9a-f]{64}")
PRODUCT=re.compile(r"C[0-9]{6}")

def sha(data):return hashlib.sha256(data).hexdigest()

def trusted_path(path, directory=True):
    p=Path(path)
    if not p.is_absolute() or p.resolve()!=p:raise ValueError("不可信路径")
    for item in (p,*p.parents):
        st=item.lstat()
        if st.st_uid!=0 or st.st_mode&0o022 or not (stat.S_ISDIR(st.st_mode) if item!=p or directory else stat.S_ISREG(st.st_mode)):
            raise ValueError("不可信存储或扫描程序权限")
    return p

def configuration():
    if os.getenv("BSV_HQ_PRODUCT_PHOTO_ENABLE")!="1":raise ValueError("图片维护尚未启用")
    root=trusted_path(os.environ.get("BSV_PRODUCT_MEDIA_ROOT",""))
    scanner=trusted_path(os.environ.get("BSV_PRODUCT_MEDIA_CLAMDSCAN",""),False)
    if scanner.name!="clamdscan" or not os.access(scanner,os.X_OK):raise ValueError("图片安全扫描不可用")
    from PIL import Image
    return root,scanner

def readiness():
    try:configuration();return True
    except (ValueError,OSError,ImportError):return False

def read_file(path,limit=MAX_IMAGE):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as src:
        st=os.fstat(src.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size>limit:raise ValueError("图片文件异常")
        data=src.read(limit+1)
    if not data or len(data)>limit:raise ValueError("图片文件大小异常")
    return data

def normalize(raw):
    from PIL import Image,ImageOps
    if not raw or len(raw)>MAX_UPLOAD:raise ValueError("请选择2.8MB以内图片")
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if image.format not in {"JPEG","PNG","WEBP"} or getattr(image,"n_frames",1)!=1:
                raise ValueError("仅接受静态 JPG、PNG、WebP 图片")
            w,h=image.size
            if min(w,h)<64 or w*h>16000000 or max(w,h)>8000:raise ValueError("图片尺寸不符合要求")
            image.load()
            oriented=ImageOps.exif_transpose(image)
            oriented.thumbnail((1600,1600))
            rgba=oriented.convert("RGBA")
            clean=Image.new("RGB",rgba.size,"white")
            clean.paste(rgba,mask=rgba.getchannel("A"))
            out=io.BytesIO();clean.save(out,format="JPEG",quality=88,optimize=True)
            data=out.getvalue()
    except (OSError,SyntaxError,Image.DecompressionBombError) as exc:raise ValueError("图片损坏或格式无效") from exc
    if len(data)>MAX_IMAGE:raise ValueError("处理后的图片过大")
    return data

def checked_upload(encoded,root,scanner):
    try:raw=base64.b64decode(encoded,validate=True)
    except (ValueError,binascii.Error) as exc:raise ValueError("图片编码无效") from exc
    if not raw or len(raw)>MAX_UPLOAD:raise ValueError("请选择2.8MB以内图片")
    # Scan original before image decoding. Missing or non-clean result fails closed.
    with tempfile.NamedTemporaryFile(dir=root,prefix=".photo-scan-") as tmp:
        tmp.write(raw);tmp.flush()
        try:r=subprocess.run([str(scanner),"--fdpass","--no-summary","--infected",tmp.name],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=15,check=False)
        except (OSError,subprocess.TimeoutExpired) as exc:raise ValueError("图片安全扫描暂不可用") from exc
        if r.returncode!=0:raise ValueError("图片未取得安全扫描通过结果")
    return normalize(raw)

def filename(digest):
    if not isinstance(digest,str) or not DIGEST.fullmatch(digest):raise ValueError("图片指纹无效")
    return "upm-"+digest+".jpg"

def write_once(path,data,mode):
    fd,tmp=tempfile.mkstemp(prefix=".photo-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as out:
            os.fchmod(out.fileno(),mode);out.write(data);out.flush();os.fsync(out.fileno())
        try:os.link(tmp,path,follow_symlinks=False)
        except FileExistsError:
            if read_file(path)!=data:raise ValueError("同名图片内容不一致")
        fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:Path(tmp).unlink(missing_ok=True)

def stage(root,data):
    digest=sha(data);path=root/filename(digest)
    if not path.exists():
        total=sum(p.lstat().st_size for p in root.glob("upm-*.jpg"))
        if total+len(data)>MAX_STAGE:raise ValueError("图片暂存空间不足，请联系总部")
    write_once(path,data,0o600)
    return {"sha256":digest,"size":len(data),"filename":filename(digest)}

def eligible(rows,product):
    if not PRODUCT.fullmatch(product):raise ValueError("仅支持已登记现场成品")
    row=next((x for x in rows["C_现场成品"] if x["id"]==product),None)
    if not row:raise ValueError("未找到正式商品")
    if row["fields"].get("二次图审核状态") not in APPROVED:raise ValueError("该商品尚无已核准图片状态，须先完成首次图片审核")
    return row

def replacement_eligible(rows,product):
    row=eligible(rows,product)
    # Existing asset IDs may be used by another authoritative system. Until C
    # proves stable-logical-ID semantics, do not change the file behind that ID.
    if str(row["fields"].get("图片素材ID") or "").strip() and os.getenv("BSV_PRODUCT_MEDIA_EXISTING_ASSET_ID_MODE")!="STABLE_LOGICAL_VERIFIED":
        raise ValueError("原图片素材ID关联尚未核验")
    return row

def inventory(rows):
    """On-demand active-source inventory; no scans or writes to another database."""
    from bsv_collab import _media_file
    items=[];counts={}
    for row in rows["C_现场成品"]:
        f=row["fields"];rid=row["id"];name=f.get("成品图文件名");asset=bool(str(f.get("图片素材ID") or "").strip())
        approved=f.get("二次图审核状态") in APPROVED
        if not name:state="NO_IMAGE"
        elif not approved:state="REVIEW_REQUIRED"
        elif _media_file(rid,name) is None:state="FILE_MISSING_OR_INVALID"
        elif re.fullmatch(r"upm-[0-9a-f]{64}\.jpg",str(name)):state="MANAGED_VERIFIED"
        else:state="LEGACY_AVAILABLE"
        counts[state]=counts.get(state,0)+1
        items.append({"product_id":rid,"name":str(row.get("name") or f.get("商品名称") or rid),"state":state,
                      "has_asset_id":asset,"replacement_eligible":approved and (not asset or os.getenv("BSV_PRODUCT_MEDIA_EXISTING_ASSET_ID_MODE")=="STABLE_LOGICAL_VERIFIED")})
    return {"counts":counts,"total":len(items),"items":items}

def validate_draft(d):
    m=d.get("managed_photo")
    if not isinstance(m,dict) or set(m)!={"sha256","size","filename"}:raise ValueError("图片审核记录不完整")
    if (d.get("kind")!="edit" or d.get("domain")!="C" or not PRODUCT.fullmatch(d.get("record_id",""))
        or m["filename"]!=filename(m["sha256"]) or d.get("fields")!={"成品图文件名":m["filename"]}
        or type(m["size"]) is not int or not 0<m["size"]<=MAX_IMAGE):raise ValueError("图片关联与批准内容不一致")
    return m

def draft_bytes(root,d):
    m=validate_draft(d)
    data=read_file(root/m["filename"])
    if len(data)!=m["size"] or sha(data)!=m["sha256"]:raise ValueError("暂存图片指纹不一致")
    return data

def install_approved(root,d,rows,apply=False):
    """Called inside existing locked raw release, after independent review and exact source checks."""
    m=validate_draft(d);replacement_eligible(rows,d["record_id"]);data=draft_bytes(root,d)
    media,_=configuration()
    folder=media/d["record_id"]
    if folder.exists():trusted_path(folder)
    if not apply:return m
    if os.geteuid()!=0:raise ValueError("仅正式发布器可写持久化图片")
    folder.mkdir(mode=0o755,exist_ok=True);trusted_path(folder)
    write_once(folder/m["filename"],data,0o644)
    if sha(read_file(folder/m["filename"]))!=m["sha256"]:raise ValueError("正式图片回读失败")
    return m
