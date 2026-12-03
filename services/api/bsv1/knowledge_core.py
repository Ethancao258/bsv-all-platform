"""Reusable pure domain core; no credentials, HTTP bypass, fake identity, or default store.
The host supplies canonical identity, real item master resolution, approval and DB access.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Callable, Mapping, Sequence
import re

class KnowledgeError(ValueError):
    def __init__(self, code, message):
        super().__init__(message); self.code=code

def fail(code, text): raise KnowledgeError(code,text)

def bounded_text(value, limit=4000):
    if not isinstance(value,str) or not value.strip() or len(value)>limit:
        fail('BAD_TEXT','文本缺失或超过长度限制')
    return value.strip()

def exact(value, required, optional=()):
    if not isinstance(value,dict) or not set(required)<=value.keys() or value.keys()-set(required)-set(optional):
        fail('BAD_SCHEMA','字段不符合制作资料契约')

def bounded_list(value, limit=100):
    if not isinstance(value,list) or len(value)>limit: fail('BAD_LIST','列表不符合契约')
    return value

def item_key(row):
    typ=row.get('item_type'); ref=bounded_text(row.get('item_id'),128)
    if typ not in ('M','P','ASSET'): fail('BAD_ITEM_TYPE','必须引用既有物料、半成品或资产ID')
    return typ,ref

@dataclass(frozen=True)
class Access:
    """Only constructed by server-side adapter after live identity/grant evaluation."""
    person_id: str
    legal_entity_id: str
    stores: frozenset[str]
    actions: frozenset[str]

def require(access, entity, store, action):
    if not access.person_id or entity!=access.legal_entity_id or action not in access.actions:
        fail('FORBIDDEN','没有该操作权限')
    if store is not None and store not in access.stores:
        fail('STORE_FORBIDDEN','没有该门店权限')

# Authorable text only; names and current public price must be resolved from existing master.
# Ingredients use quantities, tools use count or approved descriptive amount (e.g. 适量).
# Unit allowlist comes from the existing approved unit registry, not from free inference.
def validate_document(doc, resolve_item: Callable, allowed_units: set[str]):
    exact(doc,('alternative_enabled','methods'))
    if type(doc['alternative_enabled']) is not bool: fail('BAD_FLAG','替代做法开关无效')
    methods=doc['methods']; exact(methods,('standard',),('premix',))
    if doc['alternative_enabled'] and 'premix' not in methods: fail('PREMIX_REQUIRED','启用替代做法前须填写完整预调做法')
    result={'alternative_enabled':doc['alternative_enabled'],'methods':{}}
    for kind, method in methods.items():
        exact(method,('inputs','steps'),('glassware','notes','image_refs'))
        inputs=[]; seen=set(); has_premix=False
        for row in bounded_list(method['inputs']):
            exact(row,('item_type','item_id','role','amount'),('unit','note'))
            typ,ref=item_key(row); role=row['role']; amount=row['amount']
            if role not in ('ingredient','tool','garnish','consumable'): fail('BAD_ROLE','物品用途无效')
            if not resolve_item(typ,ref): fail('UNKNOWN_ITEM','未找到已登记的物品ID')
            if role=='ingredient' and typ=='ASSET': fail('BAD_INGREDIENT','资产不能作为投料原料')
            if role in ('ingredient','garnish') and typ=='P': has_premix=True
            key=(typ,ref,role)
            if key in seen: fail('DUP_INPUT','同一用途物品重复，请合并或在步骤中说明')
            seen.add(key)
            if not isinstance(amount,str): fail('BAD_AMOUNT','用量须为准确十进制文本或经批准的定性用量')
            if amount not in ('适量','按步骤'):
                try: d=Decimal(amount)
                except InvalidOperation: fail('BAD_AMOUNT','用量无效')
                if not d.is_finite() or d<=0 or d>1000000 or d.as_tuple().exponent < -6: fail('BAD_AMOUNT','用量超出允许范围')
                if not row.get('unit') or row['unit'] not in allowed_units: fail('BAD_UNIT','使用已登记单位')
            elif row.get('unit') and row['unit'] not in allowed_units: fail('BAD_UNIT','使用已登记单位')
            entry={'item_type':typ,'item_id':ref,'role':role,'amount':amount,'unit':row.get('unit','')}
            if 'note' in row: entry['note']=bounded_text(row['note'],1000)
            inputs.append(entry)
        steps=[]
        for step in bounded_list(method['steps']):
            exact(step,('text',),('duration_sec','image_ref'))
            item={'text':bounded_text(step['text'])}
            if 'duration_sec' in step:
                if type(step['duration_sec']) is not int or not 0<=step['duration_sec']<=86400: fail('BAD_DURATION','步骤时间无效')
                item['duration_sec']=step['duration_sec']
            if 'image_ref' in step: item['image_ref']=bounded_text(step['image_ref'],128)
            steps.append(item)
        if not inputs or not steps: fail('INCOMPLETE_METHOD','做法需要物品清单及制作步骤')
        if kind=='premix' and not has_premix: fail('NO_PREMIX_ITEM','预调做法必须关联实际半成品ID')
        result['methods'][kind]={'inputs':inputs,'steps':steps}
        for k in ('glassware','notes'):
            if k in method: result['methods'][kind][k]=bounded_text(method[k])
        if 'image_refs' in method:
            result['methods'][kind]['image_refs']=[bounded_text(x,128) for x in bounded_list(method['image_refs'],20)]
    return result

def validate_locations(locations):
    result=[]
    for row in bounded_list(locations,10):
        exact(row,('path',),('note','photo_ref'))
        path=[bounded_text(x,120) for x in bounded_list(row['path'],8)]
        if not path: fail('BAD_LOCATION','需要至少一层位置描述')
        entry={'path':path}
        if 'note' in row: entry['note']=bounded_text(row['note'],500)
        if 'photo_ref' in row: entry['photo_ref']=bounded_text(row['photo_ref'],128)
        result.append(entry)
    return result

def ready(readiness, revision_id, now):
    return bool(readiness and readiness.get('enabled') is True
        and str(readiness.get('revision_id'))==str(revision_id)
        and isinstance(readiness.get('valid_until'),datetime)
        and isinstance(readiness.get('checked_at'),datetime)
        and readiness['valid_until'].tzinfo is not None and readiness['checked_at'].tzinfo is not None
        and readiness['checked_at']<=now<readiness['valid_until'])

# A positive, explicit projection. No copying arbitrary source_fields, cost or supplier keys.
def project_staff(access, entity, store, release, readiness, locations: Mapping,
                  resolve_item: Callable, allowed_units: set[str], now=None):
    require(access,entity,store,'knowledge.read')
    if not store: fail('STORE_REQUIRED','请选择已授权门店')
    if not release: fail('NOT_APPROVED','本商品暂无已核准制作资料')
    if release['legal_entity_id']!=entity: fail('FORBIDDEN','制作资料不属于本法人')
    # Caller must compare source/dependency hash with the live master in a consistent snapshot.
    if release.get('dependency_current') is not True: fail('REVIEW_REQUIRED','制作资料与当前主档不一致，等待核准')
    doc=validate_document(release['document'],resolve_item,allowed_units)
    now=now or datetime.now(timezone.utc)
    revision_id=str(release['revision_id']); methods=[]
    for kind in ('standard','premix'):
        if kind=='premix' and not doc['alternative_enabled']: continue
        if kind=='premix' and not ready(readiness,revision_id,now):
            methods.append({'id':'premix','label':'替代做法（预调）','available':False,'reason':'本店预调尚未确认或确认已过期'})
            continue
        src=doc['methods'][kind]; inputs=[]
        for row in src['inputs']:
            key=item_key(row); item=resolve_item(*key)
            if not item: fail('UNKNOWN_ITEM','物品主档已失效')
            # locations is fetched only for this entity + exact authorized store.
            found=locations.get(key)
            loc=validate_locations(found or [])
            inputs.append({**row,'name':bounded_text(item['name'],200),
                          'location_state':'KNOWN' if loc else 'UNKNOWN',
                          'locations':loc})
        safe={'id':kind,'label':'标准做法' if kind=='standard' else '替代做法（预调）',
              'available':True,'inputs':inputs,'steps':src['steps']}
        for k in ('glassware','notes','image_refs'):
            if k in src: safe[k]=src[k]
        methods.append(safe)
    return {'product_id':release['product_id'],'recipe_revision_id':revision_id,
            'source_sha256':release['source_sha256'],'store_id':store,'methods':methods}
