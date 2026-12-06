"""Candidate booking/matching core (#70); no I/O, paid status from trusted ledger.

Exact maximum-cardinality then maximum normalized shared-interest score for a small
single-event cohort (<=16). Bigger events must be split into approved time/venue
cohorts or use a separately validated scalable solver. No sensitive inference.
Pair suggestions are NOT confirmations or contact disclosure. Persist bookings,
capacity, payment, confirmation and pair state through existing owner APIs.
"""
from dataclasses import dataclass
from functools import lru_cache
from datetime import datetime, timedelta, timezone

@dataclass(frozen=True)
class Candidate:
    booking_id: str
    customer_id: str
    event_id: str
    interests: frozenset[str]
    slots: frozenset[str]
    paid_verified: bool
    adult_verified: bool
    opted_in: bool
    blocked_customers: frozenset[str] = frozenset()
    meeting_goals: frozenset[str] = frozenset()
    wanted_goals: frozenset[str] = frozenset()

def eligible(p: Candidate) -> bool:
    return p.paid_verified is True and p.adult_verified is True and p.opted_in is True

def suggest_pairs(candidates: list[Candidate]) -> dict:
    if len(candidates)>16:
        raise ValueError("COHORT_LIMIT_16")
    if any(not all((p.booking_id,p.customer_id,p.event_id)) for p in candidates):
        raise ValueError("MISSING_ID")
    if len({p.event_id for p in candidates})>1:
        raise ValueError("MIXED_EVENT")
    if len({p.booking_id for p in candidates})!=len(candidates) or len({p.customer_id for p in candidates})!=len(candidates):
        raise ValueError("DUPLICATE_BOOKING_OR_CUSTOMER")
    people=sorted((p for p in candidates if eligible(p)),key=lambda p:p.booking_id)
    edges={}
    for i,a in enumerate(people):
        for j in range(i+1,len(people)):
            b=people[j]
            if b.customer_id in a.blocked_customers or a.customer_id in b.blocked_customers:
                continue
            # Voluntary non-sensitive self-described meeting goals only.
            if (a.wanted_goals and not a.wanted_goals & b.meeting_goals) or (b.wanted_goals and not b.wanted_goals & a.meeting_goals):
                continue
            shared=a.interests & b.interests
            slots=a.slots & b.slots
            if shared and slots:
                # Normalized similarity avoids rewarding profiles merely for selecting more tags.
                similarity_bps = 10000 * len(shared) // len(a.interests | b.interests)
                edges[i,j]=(similarity_bps, sorted(slots)[0], len(shared))
    @lru_cache(None)
    def solve(mask):
        if not mask:return (0,0,())
        i=(mask & -mask).bit_length()-1
        rest=mask ^ (1<<i)
        best=solve(rest)
        for j in range(i+1,len(people)):
            if not rest & (1<<j) or (i,j) not in edges:continue
            count,score,pairs=solve(rest ^ (1<<j))
            proposal=(count+1,score+edges[i,j][0],((i,j),)+pairs)
            if proposal[:2]>best[:2] or (proposal[:2]==best[:2] and proposal[2]<best[2]):
                best=proposal
        return best
    _,_,pairs=solve((1<<len(people))-1)
    used={i for pair in pairs for i in pair}
    return {"suggestions":[{"booking_ids":[people[i].booking_id,people[j].booking_id],
                            "slot":edges[i,j][1],"shared_interest_count":edges[i,j][2],"similarity_bps":edges[i,j][0]}
                           for i,j in pairs],
            "unmatched":[p.booking_id for i,p in enumerate(people) if i not in used],
            "ineligible":sorted(p.booking_id for p in candidates if not eligible(p))}

def pair_confirmed(*, first: str, second: str) -> bool:
    return first == second == "ACCEPTED"

def confirmation_due(*, event_start: datetime, at: datetime, booking_id: str,
                     state: str, both_accepted: bool, lead_minutes: int = 180) -> str | None:
    # Scheduled worker uses this stable key to reserve one internal reminder.
    # Sending is separate, via an authorized provider and durable deduplication.
    if any(x.tzinfo is None or x.utcoffset() is None for x in (event_start,at)):
        raise ValueError("SERVER_TIME_REQUIRED")
    if type(lead_minutes) is not int or not 1 <= lead_minutes <= 10080 or not booking_id:
        raise ValueError("INVALID_REMINDER")
    if state=="PAIR_ACCEPTED" and both_accepted is True and event_start-timedelta(minutes=lead_minutes)<=at<event_start:
        return "event-reconfirm:"+booking_id+":"+event_start.astimezone(timezone.utc).isoformat()
    return None
