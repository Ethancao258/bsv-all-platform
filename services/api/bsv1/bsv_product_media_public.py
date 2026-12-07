"""Public product image projection. Called only by the existing locked UPM publisher."""
from copy import deepcopy
from pathlib import Path
import re
from urllib.parse import urljoin
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler, Request
from bsv_product_media import PRODUCT,filename,validate_draft,configuration,read_file,sha,trusted_path,write_once,MAX_IMAGE

def photo_pointer(product,digest):
    if not PRODUCT.fullmatch(product):raise ValueError("invalid photo product")
    return "assets/upm-products/"+product+"/"+filename(digest)

def candidate(previous,d,receipt,active):
    m=validate_draft(d);rid=d["record_id"]
    if (d.get("status")!="RELEASE_REQUESTED" or not d.get("reviewed_by") or d.get("reviewed_by")==d.get("created_by")
        or receipt.get("draft_id")!=d.get("id") or receipt.get("status")!="RAW_REVISION_ACTIVE"
        or receipt.get("target_sha256")!=active or receipt.get("baseline_sha256")!=d.get("baseline_sha256")
        or (d.get("package") or {}).get("source_sha256")!=active):
        raise ValueError("exact approved active photo source required")
    if previous.get("schema")!="bsv.public-menu.v2" or not previous.get("sale_release_id"):raise ValueError("actual approved sale projection required")
    result=deepcopy(previous)
    matches=[i for i in result["items"] if i.get("product_id")==rid]
    if len(matches)!=1 or matches[0].get("kind")!="prepared" or matches[0].get("active") is not True:
        raise ValueError("product not currently published")
    pointer=photo_pointer(rid,m["sha256"])
    if matches[0].get("photo")==pointer:raise ValueError("no public photo change")
    matches[0]["photo"]=pointer
    return result,{"product_id":rid,"sha256":m["sha256"],"pointer":pointer}

def location(policy,photo):
    from bsv_hq_live_sale import validate_public_url
    if policy.get("upm_photo_enabled") is not True:raise ValueError("public photo not authorized")
    menu=Path(policy["public_menu_json"])
    validate_public_url(policy["public_menu_url"])
    if menu.parent.name!="data" or not policy["public_menu_url"].endswith("/data/menu-public.json"):
        raise ValueError("verify actual guest site asset layout")
    root=trusted_path(policy["public_photo_root"])
    if root!=menu.parent.parent/"assets"/"upm-products":raise ValueError("public root does not match actual menu site")
    pointer=photo_pointer(photo["product_id"],photo["sha256"])
    if photo["pointer"]!=pointer:raise ValueError("photo pointer mismatch")
    return root/photo["product_id"]/filename(photo["sha256"]),urljoin(policy["public_menu_url"],"../"+pointer)

def private_bytes(photo):
    root,_=configuration()
    path=root/photo["product_id"]/filename(photo["sha256"])
    trusted_path(path,False);raw=read_file(path)
    if sha(raw)!=photo["sha256"]:raise ValueError("canonical approved asset mismatch")
    return raw

def public_verified(policy,photo):
    path,url=location(policy,photo)
    try:
        trusted_path(path,False)
        if sha(read_file(path))!=photo["sha256"]:return False
        class NoRedirect(HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs):raise ValueError("photo redirect refused")
        with build_opener(ProxyHandler({}),NoRedirect()).open(Request(url,headers={"Accept":"image/jpeg","Cache-Control":"no-cache"}),timeout=10) as response:
            if response.headers.get_content_type()!="image/jpeg":return False
            raw=response.read(MAX_IMAGE+1)
        return len(raw)<=MAX_IMAGE and sha(raw)==photo["sha256"]
    except (OSError,ValueError):return False

def install_public(policy,photo):
    path,_=location(policy,photo);raw=private_bytes(photo)
    path.parent.mkdir(mode=0o755,exist_ok=True);trusted_path(path.parent)
    write_once(path,raw,0o644)
    return public_verified(policy,photo)

def retain_approved_pointer(menu,old,product):
    """The previous published menu is the public-photo authority, not raw workbook.
    Never silently clear existing approved pointers during a price-only re-projection.
    """
    pointer=old.get("photo")
    if not pointer:return None
    if not isinstance(pointer,str) or not re.fullmatch(r"(?:\./)?(?:assets|images)/[a-zA-Z0-9_./-]+",pointer):
        raise ValueError("existing public photo pointer needs reconciliation")
    pointer=pointer.removeprefix("./")
    if ".." in Path(pointer).parts or "." in Path(pointer).parts or menu.parent.name!="data":
        raise ValueError("existing public photo path invalid")
    site=menu.parent.parent;path=site/pointer
    if path.resolve()!=path or not path.is_file() or site not in path.parents:
        raise ValueError("existing published image missing; do not silently remove")
    match=re.fullmatch(r"assets/upm-products/(C\d{6})/upm-([a-f0-9]{64})\.jpg",pointer)
    if pointer.startswith("assets/upm-products/") and (not match or match.group(1)!=product or sha(read_file(path))!=match.group(2)):
        raise ValueError("managed public photo mismatch")
    return old["photo"]
