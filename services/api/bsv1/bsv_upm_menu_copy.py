"""UPM-02 public copy projection. No DB writes or sale authority.
The canonical product workbook and approved PG source remain authoritative.
"""
from copy import deepcopy
import hashlib
import json
import re

COPY_INPUTS={
 "C":frozenset({"产品故事","风味描述","展示风味说明","风味标签","对客风味文案"}),
 "K":frozenset({"完整商品文案"}),
}
# Bundle contents, choices and terms may affect commercial obligations.
# This adapter updates the summary only; the original approved package stays intact.
OUTPUTS={"C":("flavor","flavor_tag","story","public_flavor"),"K":("flavor",)}
FIELD_OUTPUT={"产品故事":("story",),"风味描述":("flavor",),"展示风味说明":("flavor",),
 "风味标签":("flavor_tag",),"对客风味文案":("public_flavor",),"完整商品文案":("flavor","description")}
HEX=re.compile(r"[a-f0-9]{64}")
def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def digest(value):return hashlib.sha256(canonical(value)).hexdigest()

def preview_item(pages, record_id, changes):
    from public_menu_projection import project_records
    if not re.fullmatch(r"[CK][0-9]{6}",record_id):raise ValueError("invalid ID")
    if not set(changes)<=COPY_INPUTS[record_id[0]]:raise ValueError("non-copy input")
    rows=deepcopy(pages)
    row=next((x for key,group in rows.items() if key.startswith(record_id[0]+"_") for x in group if x["id"]==record_id),None)
    if row is None or any(k not in row["fields"] for k in changes):raise ValueError("unknown record or field")
    row["fields"].update(changes)
    item=next((i for i in project_records(rows)["items"] if i["product_id"]==record_id),None)
    if item is None:raise ValueError("no public projection")
    # Return only preview copy and product title; never return draft private data.
    return {k:item[k] for k in ("product_id","name","name_en",*OUTPUTS[record_id[0]]) if k in item}

def bundle_summary(description):
    # Keep the actual choices/contents/terms of the currently approved menu.
    for section in (description or "").split("\n\n"):
        if section.startswith("商品简介：\n"):return section
    return ""

def candidate(previous, projected, draft, receipt, active_sha):
    """Build a candidate for exactly one independently approved copy-only edit.
    No additions/deletions, no price/availability/checkout mutations.
    Caller must obtain authoritative active SHA and review evidence on the server.
    """
    rid=draft.get("record_id","");domain=draft.get("domain","")
    fields=draft.get("fields") or {}
    if (domain not in COPY_INPUTS or not re.fullmatch(domain+r"[0-9]{6}",rid)
        or draft.get("kind")!="edit" or not fields or not set(fields)<=COPY_INPUTS[domain]
        or not draft.get("created_by") or not draft.get("reviewed_by") or draft["created_by"]==draft["reviewed_by"]
        or draft.get("status")!="RELEASE_REQUESTED" or not re.fullmatch(r"[a-f0-9]{32}",draft.get("id",""))
        or receipt.get("draft_id")!=draft["id"] or receipt.get("status")!="RAW_REVISION_ACTIVE"
        or receipt.get("target_sha256")!=active_sha or not HEX.fullmatch(active_sha)
        or receipt.get("baseline_sha256")!=draft.get("baseline_sha256")
        or (draft.get("package") or {}).get("source_sha256")!=active_sha):
        raise ValueError("approved copy-only raw release required")
    if previous.get("schema")!="bsv.public-menu.v2" or projected.get("schema")!="bsv.public-menu.v2":
        raise ValueError("incompatible public schema")
    old=deepcopy(previous)
    current=[x for x in old["items"] if x.get("product_id")==rid]
    new=[x for x in projected["items"] if x.get("product_id")==rid]
    if len(current)!=1 or len(new)!=1:raise ValueError("item is not already in public menu")
    x,y=current[0],new[0]
    if x.get("kind")!=y.get("kind") or x.get("kind")!=("prepared" if domain=="C" else "bundle"):
        raise ValueError("kind mismatch")
    # Copy field projection comes from approved canonical record, not browser input.
    allowed={output for field in fields for output in FIELD_OUTPUT[field]}
    for key in allowed-{"description"}:
        if key in y:x[key]=y[key]
        elif key=="public_flavor":x.pop(key,None)
    if domain=="K":
        summary=bundle_summary(y.get("description"))
        prior=x.get("description") or ""
        rest=[s for s in prior.split("\n\n") if s and not s.startswith("商品简介：\n")]
        x["description"]="\n\n".join(([summary] if summary else [])+rest)
    # Enforce exact preservation of all non-copy fields, all other products,
    # prices, sale release identity, store list, and top-level metadata.
    before=deepcopy(previous);after=deepcopy(old)
    for obj in (before,after):
        for item in obj["items"]:
            if item.get("product_id")==rid:
                for key in allowed:item.pop(key,None)
    if before!=after:raise ValueError("non-copy mutation")
    if old==previous:raise ValueError("no public copy change")
    return old
