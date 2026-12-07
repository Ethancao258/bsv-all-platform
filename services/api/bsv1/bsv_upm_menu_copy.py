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
    # Return only the fields this independent copy channel can actually publish.
    domain=record_id[0]
    validate_public_copy(domain,changes,item)
    result={k:item[k] for k in ("product_id","name","name_en",*OUTPUTS[domain]) if k in item}
    if domain=="K":
        summary=bundle_summary(item.get("description"))
        result["description"]=summary
        result["flavor"]=summary_flavor(summary)
    return result

HEADINGS=("商品简介：\n","套餐内容：\n","可选：\n","使用说明：\n")
def bundle_sections(description):
    """Only accept the known normalized projection, never guess legacy boundaries."""
    if not description:return []
    if not isinstance(description,str):raise ValueError("invalid bundle description")
    sections=description.split("\n\n")
    headings=[]
    for section in sections:
        heading=next((h for h in HEADINGS if section.startswith(h)),None)
        if heading is None or heading in headings or not section[len(heading):].strip():
            raise ValueError("ambiguous bundle description")
        headings.append(heading)
    if headings!=sorted(headings,key=HEADINGS.index):raise ValueError("unexpected bundle section order")
    return sections

def bundle_summary(description):
    return next((s for s in bundle_sections(description) if s.startswith(HEADINGS[0])),"")

def summary_flavor(summary):
    return summary[len(HEADINGS[0]):].split("\n",1)[0][:185] if summary else ""

def validate_public_copy(domain,fields,item):
    if domain=="C":
        for field,key in (("产品故事","story"),("对客风味文案","public_flavor")):
            if field in fields and not item.get(key):
                raise ValueError("public copy rejected by projection filter")
    elif "完整商品文案" in fields and not bundle_summary(item.get("description")):
        raise ValueError("bundle copy must contain a nonempty summary")

def bundle_non_summary(value):
    """Preserve every raw non-summary section, including suppressed title/notes.
    Only a single explicitly delimited or leading implicit summary is editable.
    Ambiguous headings fail closed; the commercial workflow owns those edits.
    """
    lines=str(value or "").replace("\r\n","\n").replace("\r","\n").splitlines()
    headings={"商品简介":"summary","商品介绍":"summary","套餐内容":"commercial","包含内容":"commercial","可选":"commercial","使用说明":"commercial","购买须知":"commercial","商品标题":"title","商品名称":"title"}
    section="summary"
    summary_seen=False
    commercial=[]
    for raw in lines:
        line=raw.strip()
        match=re.match(r"^(商品简介|商品介绍|套餐内容|包含内容|可选|使用说明|购买须知|商品标题|商品名称)(?:[：:]|$)",line)
        if match:
            title=match.group(1)
            # The actual projection recognizes fullwidth colon only; ASCII variants
            # are ambiguous, so do not treat them as editable summary text.
            if line.startswith(title+":"):raise ValueError("COMMERCIAL_COPY_EDIT")
            section=headings[title]
            if section=="summary":
                if summary_seen:raise ValueError("COMMERCIAL_COPY_EDIT")
                summary_seen=True
            else:commercial.append(raw)
        elif section!="summary":commercial.append(raw)
    return tuple(commercial)

def check_copy_edit(pages, record_id, fields):
    """Validate the raw edit before a durable draft is created.
    A copy edit cannot be used as a backdoor for a commercial or recipe edit.
    """
    domain=record_id[0]
    copy_keys=set(fields)&COPY_INPUTS.get(domain,frozenset())
    if not copy_keys:return
    if set(fields)!=copy_keys:raise ValueError("MIXED_COPY_EDIT")
    preview_item(pages,record_id,fields)
    if domain=="K":
        from public_menu_projection import project_records
        before=next(x for x in project_records(pages)["items"] if x["product_id"]==record_id)
        # Keep the exact original commercial text, not just the filtered view.
        original=next(x["fields"]["完整商品文案"] for k,group in pages.items() if k.startswith("K_") for x in group if x["id"]==record_id)
        if bundle_non_summary(original)!=bundle_non_summary(fields["完整商品文案"]):
            raise ValueError("COMMERCIAL_COPY_EDIT")
        # A legacy commercial section must also have an unambiguous normalized shape.
        bundle_sections(before.get("description"))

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
    validate_public_copy(domain,fields,y)
    allowed={output for field in fields for output in FIELD_OUTPUT[field]}
    for key in allowed-{"description"}:
        if key in y:x[key]=y[key]
        elif key=="public_flavor":x.pop(key,None)
    if domain=="K":
        summary=bundle_summary(y.get("description"))
        rest=[s for s in bundle_sections(x.get("description")) if not s.startswith(HEADINGS[0])]
        x["description"]="\n\n".join([summary]+rest)
        x["flavor"]=summary_flavor(summary)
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
