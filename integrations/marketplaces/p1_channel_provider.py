"""Future Meituan/Douyin order, voucher and settlement ports."""
from typing import Protocol

class ChannelProvider(Protocol):
    def query_order(self, external_order_id: str) -> dict: ...
    def redeem(self, *, voucher_ref: str, store_ref: str, request_id: str) -> dict: ...
    def reverse_redemption(self, *, redemption_ref: str, request_id: str) -> dict: ...
    def settlement(self, *, cursor: str | None) -> dict: ...

class DisabledChannelProvider:
    # TODO(PROVIDER_INTEGRATION): merchant/store mapping, authorized endpoints,
    # signature, replay prevention, idempotent redemption and settlement matching.
    def _blocked(self, *args, **kwargs):
        raise RuntimeError("MARKETPLACE_PROVIDER_NOT_CONNECTED")
    query_order = redeem = reverse_redemption = settlement = _blocked
