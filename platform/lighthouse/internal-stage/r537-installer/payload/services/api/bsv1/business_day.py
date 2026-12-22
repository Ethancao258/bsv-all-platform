"""Pure candidate reporting contract. No I/O, no new DB, no payment provider claims."""
from datetime import datetime, timedelta, time, date
from zoneinfo import ZoneInfo
from dataclasses import dataclass
from typing import Iterable
import re

@dataclass(frozen=True)
class DayPolicy:
    version:str
    cutoff:str='03:00'
    timezone:str='Asia/Shanghai'
    def __post_init__(self):
        if not self.version or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',self.cutoff):
            raise ValueError('invalid version or cutoff')
        if self.timezone!='Asia/Shanghai':raise ValueError('BSV China store timezone required')
    def bounds(self, day:date):
        if type(day) is not date:raise ValueError('date required')
        tz=ZoneInfo(self.timezone);t=time.fromisoformat(self.cutoff)
        return datetime.combine(day,t,tz),datetime.combine(day+timedelta(days=1),t,tz)
    def business_date(self, when:datetime)->date:
        if not isinstance(when,datetime) or when.tzinfo is None or when.utcoffset() is None:
            raise ValueError('timezone-aware timestamp required')
        local=when.astimezone(ZoneInfo(self.timezone))
        return (local-timedelta(hours=int(self.cutoff[:2]),minutes=int(self.cutoff[3:]))).date()

@dataclass(frozen=True)
class Receipt:
    store:str
    channel:str
    merchant:str
    event_id:str
    happened_at:datetime
    cents:int
    state:str # VERIFIED_PAID, VERIFIED_REFUNDED, PENDING, UNVERIFIED, FAILED
    employee_id:str|None=None
    shared_actor:bool=False
    policy_version:str=''
    business_date:date|None=None

def summarize(events:Iterable[Receipt],policy:DayPolicy):
    """Group immutable verified externally reconciled amounts only, with explicit refunds.
    Source must supply canonical monetary event IDs; coupon face value is NOT receipt value.
    Timestamp, day and policy version stored at posting, never retrospectively overwritten.
    """
    seen={}; store_totals={}; individual={}; pending=0
    for e in events:
        if not all(isinstance(v,str) and v for v in (e.store,e.channel,e.merchant,e.event_id)):raise ValueError('missing event identity')
        if type(e.cents) is not int:raise ValueError('integer cents required')
        if e.state not in {'VERIFIED_PAID','VERIFIED_REFUNDED','PENDING','UNVERIFIED','FAILED'}:raise ValueError('unknown state')
        if e.cents<0:raise ValueError('use positive absolute event cents')
        if e.policy_version!=policy.version or e.business_date!=policy.business_date(e.happened_at):raise ValueError('immutable day/policy mismatch')
        key=(e.channel,e.merchant,e.event_id)
        if key in seen:
            if seen[key]!=e:raise ValueError('conflicting duplicate event')
            continue
        seen[key]=e
        if e.state not in {'VERIFIED_PAID','VERIFIED_REFUNDED'}:
            pending+=1;continue
        n=e.cents if e.state=='VERIFIED_PAID' else -e.cents
        group=(e.store,e.business_date)
        store_totals[group]=store_totals.get(group,0)+n
        if e.employee_id and not e.shared_actor:
            group=(e.store,e.business_date,e.employee_id)
            individual[group]=individual.get(group,0)+n
    return {'store_net_receipt_cents':store_totals,'individual_attributable_cents':individual,'unverified_event_count':pending}
