"""Candidate PostgreSQL adapter. Caller owns a single DB transaction and live auth.
Do not expose these functions as anonymous routes or grant the HTTP role write access.
Existing approved draft/release worker calls publish_* after verified approval receipt.
Host callbacks must use the SAME transaction for master validation, dependency hash,
store ownership, audit and outbox; no external round trips during locks.
"""
from datetime import datetime, timezone
import json, re
from uuid import UUID
from knowledge_core import (require, validate_document, validate_locations, item_key,
                            project_staff, fail, bounded_text)

def jsonb(x): return json.dumps(x,ensure_ascii=False,separators=(',',':'))
def as_uuid(x):
    try: return str(UUID(str(x)))
    except (ValueError,TypeError,AttributeError): fail('BAD_ID','无效版本标识')
def sha(x):
    if not isinstance(x,str) or not re.fullmatch(r'[a-f0-9]{64}',x): fail('BAD_SHA','无效来源校验值')
    return x

def rows(cur):
    names=[x[0] for x in cur.description]
    return [dict(zip(names,row)) for row in cur.fetchall()]

def lock(cur, *parts):
    cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',(jsonb(parts),))

def recipe_head(cur, entity, product):
    cur.execute('SELECT revision_id FROM catalog.knowledge_recipe_head WHERE legal_entity_id=%s AND product_id=%s',(entity,product))
    row=cur.fetchone();return str(row[0]) if row else None

def publish_recipe(cur, *, author, reviewer, entity, product, document, revision_id,
                   expected_head, source_sha, dependency_sha, approval_ref, host):
    """host validates receipt/real product/refs/media/units + current hashes; audit is atomic.
    author/reviewer are trusted live Access instances, not JSON from client. Idempotency
    key is the approved draft's persistent revision UUID, not a new random retry ID.
    """
    require(author,entity,None,'knowledge.recipe.draft')
    require(reviewer,entity,None,'knowledge.recipe.review')
    if author.person_id==reviewer.person_id: fail('SELF_REVIEW','提交人不能审核本人制作标准')
    revision_id=as_uuid(revision_id); expected_head=as_uuid(expected_head) if expected_head else None
    source_sha=sha(source_sha); dependency_sha=sha(dependency_sha)
    approval_ref=bounded_text(approval_ref,256)
    # Validate under lock; host also serializes against catalog source activation.
    lock(cur,'knowledge-recipe',entity,product)
    host.require_product(cur,entity,product)
    doc=validate_document(document,lambda t,i:host.resolve_item(cur,entity,t,i),host.units(cur,entity))
    host.require_media(cur,entity,doc)
    host.require_approved_receipt(cur,approval_ref,entity,product,author.person_id,reviewer.person_id,
                                  revision_id,expected_head,source_sha,dependency_sha,doc)
    cur.execute('SELECT legal_entity_id,product_id,parent_revision_id,source_sha256,dependency_sha256,document,authored_by,reviewed_by,approval_ref FROM catalog.knowledge_recipe_revision WHERE revision_id=%s',(revision_id,))
    old=cur.fetchone()
    if old:
        expected=(entity,product,expected_head,source_sha,dependency_sha,doc,author.person_id,reviewer.person_id,approval_ref)
        actual=tuple(old[:2])+(str(old[2]) if old[2] else None,)+tuple(old[3:])
        if actual!=expected: fail('IDEMPOTENCY_CONFLICT','同一操作编号对应不同内容')
        return {'revision_id':revision_id,'active':recipe_head(cur,entity,product)==revision_id,'replayed':True}
    if recipe_head(cur,entity,product)!=expected_head: fail('STALE_HEAD','制作标准已更新，请重新加载差异并审核')
    if host.current_hashes(cur,entity,product,doc)!=(source_sha,dependency_sha): fail('STALE_SOURCE','主档或依赖已变化，重新审核')
    cur.execute('''INSERT INTO catalog.knowledge_recipe_revision
        (revision_id,legal_entity_id,product_id,parent_revision_id,source_sha256,dependency_sha256,document,authored_by,reviewed_by,approval_ref)
        VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s)''',
        (revision_id,entity,product,expected_head,source_sha,dependency_sha,jsonb(doc),author.person_id,reviewer.person_id,approval_ref))
    cur.execute('''INSERT INTO catalog.knowledge_recipe_head (legal_entity_id,product_id,revision_id) VALUES (%s,%s,%s)
        ON CONFLICT (legal_entity_id,product_id) DO UPDATE SET revision_id=EXCLUDED.revision_id''',(entity,product,revision_id))
    host.audit(cur,'knowledge.recipe.activated',entity,None,reviewer.person_id,revision_id)
    return {'revision_id':revision_id,'active':True,'replayed':False}

def read_staff(cur, *, access, entity, store, product, host, now=None):
    require(access,entity,store,'knowledge.read')
    if not store: fail('STORE_REQUIRED','请选择已授权门店')
    host.require_store(cur,entity,store)
    host.require_product(cur,entity,product)
    # Caller uses one REPEATABLE READ read-only transaction; grant reevaluation is live.
    cur.execute('''SELECT r.* FROM catalog.knowledge_recipe_head h JOIN catalog.knowledge_recipe_revision r
        ON (r.legal_entity_id,r.product_id,r.revision_id)=(h.legal_entity_id,h.product_id,h.revision_id)
        WHERE h.legal_entity_id=%s AND h.product_id=%s''',(entity,product))
    releases=rows(cur)
    if not releases: fail('NOT_APPROVED','本商品暂无已核准制作资料')
    release=releases[0]; doc=release['document']
    # A global source SHA can change for unrelated product edits; the dependency hash
    # determines semantic freshness of this exact product and referenced content.
    _,current_dependency=host.current_hashes(cur,entity,product,doc)
    release['dependency_current']=current_dependency==release['dependency_sha256']
    cur.execute('''SELECT enabled,revision_id,checked_at,valid_until FROM catalog.knowledge_premix_readiness
        WHERE legal_entity_id=%s AND store_id=%s AND product_id=%s AND revision_id=%s''',
        (entity,store,product,release['revision_id']))
    readiness=rows(cur)
    keys={item_key(x) for method in doc['methods'].values() for x in method['inputs']}
    # Single store-scoped query; do not read other stores or use a shared fallback.
    cur.execute('''SELECT r.item_type,r.item_id,r.locations FROM catalog.knowledge_location_head h
      JOIN catalog.knowledge_location_revision r ON (r.legal_entity_id,r.store_id,r.item_type,r.item_id,r.location_revision_id)=
      (h.legal_entity_id,h.store_id,h.item_type,h.item_id,h.location_revision_id)
      WHERE h.legal_entity_id=%s AND h.store_id=%s AND h.item_id=ANY(%s)''',
      (entity,store,sorted({i for _,i in keys})))
    loc={ (x['item_type'],x['item_id']):x['locations'] for x in rows(cur) if (x['item_type'],x['item_id']) in keys}
    # Resolve names from master in one batch. Host returns only approved visible refs.
    items=host.resolve_items(cur,entity,keys)
    return project_staff(access,entity,store,release,readiness[0] if readiness else None,
                         loc,lambda t,i:items.get((t,i)),host.units(cur,entity),now)

def publish_location(cur, *, verifier, entity, store, item_type, item_id, locations,
                     revision_id, expected_head, evidence_ref, host):
    require(verifier,entity,store,'knowledge.location.verify')
    if not store: fail('STORE_REQUIRED','请选择已授权门店')
    revision_id=as_uuid(revision_id); expected_head=as_uuid(expected_head) if expected_head else None
    key=item_key({'item_type':item_type,'item_id':item_id}); evidence_ref=bounded_text(evidence_ref,256)
    loc=validate_locations(locations)
    lock(cur,'knowledge-location',entity,store,*key)
    host.require_store(cur,entity,store)
    if not host.resolve_item(cur,entity,*key): fail('UNKNOWN_ITEM','物品未登记')
    host.require_location_evidence(cur,entity,store,key,loc,evidence_ref,verifier.person_id)
    cur.execute('''SELECT location_revision_id FROM catalog.knowledge_location_head
        WHERE legal_entity_id=%s AND store_id=%s AND item_type=%s AND item_id=%s''',(entity,store,*key))
    current=cur.fetchone(); current=str(current[0]) if current else None
    cur.execute('''SELECT legal_entity_id,store_id,item_type,item_id,parent_revision_id,locations,verified_by,evidence_ref
        FROM catalog.knowledge_location_revision WHERE location_revision_id=%s''',(revision_id,))
    prior=cur.fetchone()
    if prior:
        actual=tuple(prior[:4])+(str(prior[4]) if prior[4] else None,)+tuple(prior[5:])
        if actual!=(entity,store,*key,expected_head,loc,verifier.person_id,evidence_ref): fail('IDEMPOTENCY_CONFLICT','重复操作内容不一致')
        return {'revision_id':revision_id,'active':current==revision_id,'replayed':True}
    if current!=expected_head: fail('STALE_LOCATION','位置已被更新，重新加载确认')
    cur.execute('''INSERT INTO catalog.knowledge_location_revision
       (location_revision_id,legal_entity_id,store_id,item_type,item_id,parent_revision_id,locations,verified_by,evidence_ref)
       VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s)''',
       (revision_id,entity,store,*key,expected_head,jsonb(loc),verifier.person_id,evidence_ref))
    cur.execute('''INSERT INTO catalog.knowledge_location_head(legal_entity_id,store_id,item_type,item_id,location_revision_id)
       VALUES (%s,%s,%s,%s,%s) ON CONFLICT (legal_entity_id,store_id,item_type,item_id)
       DO UPDATE SET location_revision_id=EXCLUDED.location_revision_id''',(entity,store,*key,revision_id))
    host.audit(cur,'knowledge.location.verified',entity,store,verifier.person_id,revision_id)
    return {'revision_id':revision_id,'active':True,'replayed':False}

def confirm_premix(cur, *, verifier, entity, store, product, revision_id, enabled,
                   valid_until, evidence_ref, host, now=None):
    require(verifier,entity,store,'knowledge.premix.verify')
    if not store: fail('STORE_REQUIRED','请选择已授权门店')
    if type(enabled) is not bool: fail('BAD_FLAG','启用状态无效')
    now=now or datetime.now(timezone.utc); revision_id=as_uuid(revision_id)
    if not isinstance(valid_until,datetime) or valid_until.tzinfo is None or valid_until<=now:
        fail('BAD_EXPIRY','请核对确认有效期')
    lock(cur,'knowledge-recipe',entity,product)
    host.require_store(cur,entity,store)
    if recipe_head(cur,entity,product)!=revision_id: fail('STALE_HEAD','制作标准已更新')
    cur.execute('SELECT document FROM catalog.knowledge_recipe_revision WHERE revision_id=%s',(revision_id,))
    doc=cur.fetchone()[0]
    if enabled and not doc['alternative_enabled']: fail('PREMIX_DISABLED','总部尚未开放预调做法')
    # Verify actual premix label, compatible batch/version, date and condition; never infer stock.
    host.require_premix_evidence(cur,entity,store,product,doc,enabled,valid_until,evidence_ref,verifier.person_id)
    cur.execute('''INSERT INTO catalog.knowledge_premix_readiness
      (legal_entity_id,store_id,product_id,revision_id,enabled,checked_by,checked_at,valid_until,evidence_ref)
      VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
      ON CONFLICT(legal_entity_id,store_id,product_id,revision_id) DO UPDATE SET
      enabled=EXCLUDED.enabled,checked_by=EXCLUDED.checked_by,checked_at=EXCLUDED.checked_at,
      valid_until=EXCLUDED.valid_until,evidence_ref=EXCLUDED.evidence_ref''',
      (entity,store,product,revision_id,enabled,verifier.person_id,now,valid_until,evidence_ref))
    host.audit(cur,'knowledge.premix.confirmed',entity,store,verifier.person_id,revision_id)
