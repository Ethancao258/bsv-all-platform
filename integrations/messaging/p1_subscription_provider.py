"""Future message adapter. User opt-in and actual template are mandatory.

TODO(PROVIDER_INTEGRATION): wx.requestSubscribeMessage is a user-initiated
client action; server subscribeMessage.send only for approved template and
available authorization. Do not treat a one-time grant as unlimited consent.
"""
from typing import Protocol

class SubscriptionProvider(Protocol):
    def send(self, *, recipient_ref: str, template_ref: str, grant_ref: str,
             fields: dict[str,str], idempotency_key: str) -> str: ...

class DisabledSubscriptionProvider:
    # TODO(PROVIDER_INTEGRATION): grant consumption, template validation,
    # provider receipt, retries, dead-letter and consent withdrawal.
    def send(self, **kwargs):
        raise RuntimeError("MESSAGE_PROVIDER_NOT_CONNECTED")
