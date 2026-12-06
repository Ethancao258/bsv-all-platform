"""Candidate ports only. No network, secrets, or simulated success.

TODO(PROVIDER_INTEGRATION): WeChat Pay v3 mini-program, JSAPI and H5 must
use their respective approved channels. Alipay WAP uses a separate adapter.
Caller must resolve order and merchant from trusted existing ledgers, not JSON
submitted by the customer. These value types do not authenticate a callback.
"""
from dataclasses import dataclass
from typing import Protocol

class ProviderNotConnected(RuntimeError):
    pass

@dataclass(frozen=True)
class PaymentFact:
    order_id: str
    legal_entity_id: str
    store_id: str
    amount_fen: int
    currency: str
    reference: str
    state: str

def require_payment(fact: PaymentFact, *, order_id: str, legal_entity_id: str,
                    store_id: str, amount_fen: int) -> None:
    # Only a trusted owner-ledger adapter may construct the fact.
    if type(amount_fen) is not int or amount_fen <= 0:
        raise ValueError("INVALID_AMOUNT")
    if (type(fact.amount_fen) is not int or fact.amount_fen != amount_fen
        or fact.currency != "CNY" or fact.state != "CONFIRMED"
        or not fact.reference or not all((order_id, legal_entity_id, store_id))
        or (fact.order_id, fact.legal_entity_id, fact.store_id) !=
           (order_id, legal_entity_id, store_id)):
        raise ValueError("PAYMENT_NOT_CONFIRMED")

class PaymentProvider(Protocol):
    def create(self, *, order_id: str, merchant_ref: str, amount_fen: int,
               channel: str, idempotency_key: str) -> dict: ...
    def query(self, *, order_id: str, merchant_ref: str) -> PaymentFact: ...
    def verify_callback(self, raw_body: bytes, headers: dict[str,str]) -> PaymentFact: ...
    def refund(self, *, order_id: str, refund_id: str, amount_fen: int) -> dict: ...

class DisabledPaymentProvider:
    # TODO(PROVIDER_INTEGRATION): verified merchant binding, signature/decryption,
    # exact currency/amount, unique provider transaction IDs, refund reconciliation.
    def _blocked(self, *args, **kwargs):
        raise ProviderNotConnected("PAYMENT_PROVIDER_NOT_CONNECTED")
    create = query = verify_callback = refund = _blocked
