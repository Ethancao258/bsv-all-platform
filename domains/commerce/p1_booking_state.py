"""Pure booking transitions, no DB or routes. Existing commerce owner must
reserve capacity, lock booking/pair, check real actor/eligibility, version,
idempotency and trusted payment, persist atomically with audit/outbox.
No automatic refund or contact disclosure; no payment status from client.
"""
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from integrations.payment.p1_provider_contract import PaymentFact, require_payment

@dataclass(frozen=True)
class Booking:
    booking_id: str
    event_id: str
    customer_id: str
    order_id: str
    legal_entity_id: str
    store_id: str
    amount_fen: int
    event_start: datetime
    policy_version: str
    state: str = "PENDING_PAYMENT"
    pair_id: str | None = None
    payment_ref: str | None = None

def valid_time(booking: Booking, at: datetime):
    if any(x.tzinfo is None or x.utcoffset() is None for x in (booking.event_start,at)):
        raise ValueError("SERVER_TIME_REQUIRED")

def verify_booking_payment(booking: Booking, fact: PaymentFact, *, at: datetime) -> Booking:
    valid_time(booking,at)
    require_payment(fact, order_id=booking.order_id, legal_entity_id=booking.legal_entity_id,
                    store_id=booking.store_id, amount_fen=booking.amount_fen)
    if booking.payment_ref == fact.reference and booking.payment_ref:
        return booking
    if booking.state != "PENDING_PAYMENT" or at >= booking.event_start:
        raise ValueError("BOOKING_PAYMENT_STATE_CONFLICT")
    return replace(booking,state="PAID",payment_ref=fact.reference)

def propose_pair(booking: Booking, *, pair_id: str) -> Booking:
    if not pair_id or not booking.payment_ref or booking.state != "PAID":
        raise ValueError("PAID_BOOKING_REQUIRED")
    return replace(booking,state="PAIR_PROPOSED",pair_id=pair_id)

def accept_pair(booking: Booking, *, pair_id: str) -> Booking:
    if booking.pair_id != pair_id or not pair_id or booking.state not in {"PAIR_PROPOSED","PAIR_ACCEPTED"}:
        raise ValueError("PAIR_STATE_CONFLICT")
    return replace(booking,state="PAIR_ACCEPTED")

def reconfirm(booking: Booking, *, pair_id: str, both_accepted: bool, at: datetime, lead_minutes: int=180) -> Booking:
    valid_time(booking,at)
    # both_accepted is resolved by the trusted owner transaction for both bookings.
    if type(lead_minutes) is not int or not 1 <= lead_minutes <= 10080:
        raise ValueError("INVALID_REMINDER")
    if booking.pair_id != pair_id or not pair_id or both_accepted is not True or booking.state not in {"PAIR_ACCEPTED","RECONFIRMED"} or not booking.event_start-timedelta(minutes=lead_minutes)<=at<booking.event_start:
        raise ValueError("CONFIRMATION_NOT_ALLOWED")
    return replace(booking,state="RECONFIRMED")

def check_in(booking: Booking, *, at: datetime, early_minutes: int=30, late_minutes: int=30) -> Booking:
    valid_time(booking,at)
    if any(type(v) is not int or not 0 <= v <= 180 for v in (early_minutes,late_minutes)):
        raise ValueError("INVALID_CHECKIN_POLICY")
    if booking.state != "RECONFIRMED" or not booking.payment_ref or not booking.pair_id or not booking.event_start-timedelta(minutes=early_minutes)<=at<=booking.event_start+timedelta(minutes=late_minutes):
        raise ValueError("CHECKIN_NOT_ALLOWED")
    return replace(booking,state="CHECKED_IN")

def cancel_booking(booking: Booking) -> Booking:
    # Owner must also resolve the other participant and apply disclosed policy.
    if booking.state in {"CANCELLED","REFUND_REVIEW"}:
        return booking
    if booking.state=="CHECKED_IN":
        raise ValueError("ATTENDANCE_ALREADY_RECORDED")
    return replace(booking,state="REFUND_REVIEW" if booking.payment_ref else "CANCELLED")
