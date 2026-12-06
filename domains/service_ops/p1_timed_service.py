"""Pure candidate timed-service rules (#69). No DB or web routes.
The authorized service transaction must load authoritative payment and member
facts, lock order/person/session, enforce unique start and persist transition +
audit/outbox atomically. Never accept a browser-supplied payment fact or clock.
"""
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from math import ceil
from integrations.payment.p1_provider_contract import PaymentFact, require_payment

def require_aware(value: datetime):
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("SERVER_TIME_REQUIRED")

@dataclass(frozen=True)
class TimedService:
    session_id: str
    customer_id: str
    order_id: str
    legal_entity_id: str
    store_id: str
    table_id: str
    policy_version: str
    started_at: datetime
    ends_at: datetime
    state: str = "ACTIVE"
    stopped_at: datetime | None = None

    def remaining_seconds(self, at: datetime) -> int:
        require_aware(at)
        if at < self.started_at:
            raise ValueError("CLOCK_REGRESSION")
        if self.state != "ACTIVE":
            return 0
        return max(0, ceil((self.ends_at - at).total_seconds()))

    def may_serve(self, at: datetime) -> bool:
        require_aware(at)
        if at < self.started_at:
            raise ValueError("CLOCK_REGRESSION")
        return self.state == "ACTIVE" and at < self.ends_at

def start_service(*, session_id: str, customer_id: str, order_id: str,
                  legal_entity_id: str, store_id: str, table_id: str,
                  policy_version: str, duration_minutes: int, at: datetime,
                  fee_fen: int, deposit_fen: int, payment: PaymentFact,
                  age_verified: bool, member_verified: bool) -> TimedService:
    require_aware(at)
    if not all((session_id, customer_id, order_id, legal_entity_id, store_id, table_id, policy_version)):
        raise ValueError("MISSING_SCOPE")
    if age_verified is not True or member_verified is not True:
        raise ValueError("SERVICE_ELIGIBILITY_REQUIRED")
    if type(duration_minutes) is not int or not 1 <= duration_minutes <= 1440:
        raise ValueError("INVALID_DURATION")
    if type(fee_fen) is not int or type(deposit_fen) is not int or fee_fen <= 0 or deposit_fen < 0:
        raise ValueError("INVALID_PRICE")
    require_payment(payment, order_id=order_id, legal_entity_id=legal_entity_id,
                    store_id=store_id, amount_fen=fee_fen+deposit_fen)
    return TimedService(session_id,customer_id,order_id,legal_entity_id,store_id,
                        table_id,policy_version,at,at+timedelta(minutes=duration_minutes))

def stop_service(session: TimedService, *, at: datetime, reason: str) -> TimedService:
    require_aware(at)
    if at < session.started_at:
        raise ValueError("CLOCK_REGRESSION")
    if reason not in {"ENDED","SAFETY_STOP","EXPIRED"}:
        raise ValueError("INVALID_STOP_REASON")
    if session.state != "ACTIVE":
        return session
    if reason == "EXPIRED" and at < session.ends_at:
        raise ValueError("NOT_EXPIRED")
    return replace(session,state=reason,stopped_at=at)

def deposit_refund(*, deposit_fen: int, approved_cost_fen: int,
                   evidence_ref: str | None, approval_ref: str | None) -> int:
    # Proposed refund only; never moves money. Cost approval must be authoritative.
    if any(type(x) is not int for x in (deposit_fen,approved_cost_fen)):
        raise ValueError("INVALID_AMOUNT")
    if not 0 <= approved_cost_fen <= deposit_fen:
        raise ValueError("INVALID_AMOUNT")
    if approved_cost_fen and not (evidence_ref and approval_ref):
        raise ValueError("CLEANING_REVIEW_REQUIRED")
    return deposit_fen-approved_cost_fen
