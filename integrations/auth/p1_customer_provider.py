"""Future customer identity channel ports; existing customer_growth owns identity.

TODO(PROVIDER_INTEGRATION): wx.login -> server code2Session, separately consented
getPhoneNumber dynamic code exchange. AppID-scoped openid; unionid only when
actually issued and verified. Never auto-merge accounts on nickname.
No credentials or fake verified users. H5 OAuth remains independent.
"""
from typing import Protocol
from dataclasses import dataclass

@dataclass(frozen=True)
class VerifiedSubject:
    provider: str
    app_id: str
    subject: str

class CustomerProvider(Protocol):
    def exchange_login_code(self, code: str) -> VerifiedSubject: ...
    def exchange_phone_code(self, code: str) -> str: ...

class DisabledCustomerProvider:
    # TODO(PROVIDER_INTEGRATION): short-lived code, app binding, server-side
    # credential handling, rate limits, replay prevention and account linking.
    def _blocked(self, *args, **kwargs):
        raise RuntimeError("CUSTOMER_PROVIDER_NOT_CONNECTED")
    exchange_login_code = exchange_phone_code = _blocked
