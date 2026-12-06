import unittest
from datetime import datetime, timezone, timedelta
from dataclasses import replace
from integrations.payment.p1_provider_contract import PaymentFact, DisabledPaymentProvider, ProviderNotConnected, require_payment
from integrations.auth.p1_customer_provider import DisabledCustomerProvider
from integrations.messaging.p1_subscription_provider import DisabledSubscriptionProvider
from integrations.marketplaces.p1_channel_provider import DisabledChannelProvider
from domains.service_ops.p1_timed_service import start_service, stop_service, deposit_refund
from domains.commerce.p1_event_matching import Candidate, suggest_pairs, pair_confirmed, confirmation_due

class SprintRules(unittest.TestCase):
    def setUp(self):
        self.at=datetime(2026,12,6,12,tzinfo=timezone.utc)
        self.fact=PaymentFact("O","L","S",9800,"CNY","R","CONFIRMED")
    def service(self, **kw):
        args=dict(session_id="X",customer_id="C",order_id="O",legal_entity_id="L",
            store_id="S",table_id="T",policy_version="V",duration_minutes=120,at=self.at,
            fee_fen=6800,deposit_fen=3000,payment=self.fact,age_verified=True,member_verified=True)
        args.update(kw)
        return start_service(**args)
    def test_personal_timer(self):
        a=self.service()
        b=self.service(session_id="Y",customer_id="D",at=self.at+timedelta(minutes=30))
        at=self.at+timedelta(minutes=120)
        self.assertFalse(a.may_serve(at))
        self.assertEqual(b.remaining_seconds(at),1800)
    def test_payment_scope_amount_eligibility(self):
        for kw in (dict(store_id="OTHER"),dict(fee_fen=1),dict(age_verified=False),
                   dict(member_verified=False),dict(payment=replace(self.fact,state="PENDING")),
                   dict(duration_minutes=True),dict(at=self.at.replace(tzinfo=None))):
            with self.assertRaises(ValueError):self.service(**kw)
    def test_safety_and_deposit(self):
        a=self.service()
        b=stop_service(a,at=self.at,reason="SAFETY_STOP")
        self.assertFalse(b.may_serve(self.at))
        self.assertEqual(stop_service(b,at=self.at,reason="ENDED"),b)
        self.assertEqual(deposit_refund(deposit_fen=3000,approved_cost_fen=0,evidence_ref=None,approval_ref=None),3000)
        with self.assertRaises(ValueError):deposit_refund(deposit_fen=3000,approved_cost_fen=1000,evidence_ref=None,approval_ref=None)
    def p(self,i,tags,**kw):
        return Candidate(str(i),"C"+str(i),"E",frozenset(tags),frozenset({"slot"}),**({"paid_verified":True,"adult_verified":True,"opted_in":True}|kw))
    def test_maximum_matching(self):
        p=[self.p(1,["a","b"]),self.p(2,["a","c"]),self.p(3,["b"]),self.p(4,["c"])]
        result=suggest_pairs(p)
        self.assertEqual(len(result["suggestions"]),2)
        self.assertEqual(result,suggest_pairs(list(reversed(p))))
    def test_blocking_and_unpaid(self):
        p=[self.p(1,["a"],blocked_customers=frozenset({"C2"})),self.p(2,["a"]),
           self.p(3,["a"],paid_verified=False)]
        r=suggest_pairs(p)
        self.assertEqual(r["suggestions"],[])
        self.assertEqual(r["ineligible"],["3"])
        with self.assertRaises(ValueError):suggest_pairs([p[0],p[0]])
    def test_confirm_reminder(self):
        self.assertFalse(pair_confirmed(first="ACCEPTED",second="PENDING"))
        self.assertTrue(pair_confirmed(first="ACCEPTED",second="ACCEPTED"))
        event=self.at+timedelta(hours=2)
        a=confirmation_due(event_start=event,at=self.at,booking_id="B",state="AWAITING_RECONFIRMATION")
        self.assertIsNotNone(a)
        self.assertEqual(a,confirmation_due(event_start=event,at=self.at+timedelta(minutes=1),booking_id="B",state="AWAITING_RECONFIRMATION"))
        self.assertIsNone(confirmation_due(event_start=event,at=event,booking_id="B",state="AWAITING_RECONFIRMATION"))
    def test_providers_fail_closed(self):
        for call in (lambda:DisabledPaymentProvider().create(),lambda:DisabledCustomerProvider().exchange_login_code("x"),
                     lambda:DisabledSubscriptionProvider().send(),lambda:DisabledChannelProvider().query_order("x")):
            with self.assertRaises(RuntimeError):call()

if __name__=="__main__":unittest.main()
