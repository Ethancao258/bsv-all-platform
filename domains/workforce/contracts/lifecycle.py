"""Contract lifecycle policy: no I/O, auth or provider verification in this module.

Call only inside a transaction after row locking, scoped authorization and
idempotency checks. Never construct evidence from untrusted client claims.
"""
from enum import Enum
from dataclasses import dataclass
from datetime import datetime
import re

class State(str, Enum):
    DRAFT = "DRAFT"
    REVIEW = "REVIEW"
    APPROVED = "APPROVED"
    ISSUING = "ISSUING"
    AWAITING_SIGNATURE = "AWAITING_SIGNATURE"
    SIGNED_PENDING_ARCHIVE = "SIGNED_PENDING_ARCHIVE"
    ARCHIVED = "ARCHIVED"
    DECLINED = "DECLINED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"

class ContractPolicyError(ValueError):
    pass

def require(ok, message):
    if not ok:
        raise ContractPolicyError(message)

def digest_ok(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None

@dataclass(frozen=True)
class ArchiveEvidence:
    """Trusted server-side results, not a request-body DTO."""
    channel: str
    issued_sha256: str
    final_sha256: str
    evidence_sha256: str
    all_parties_verified: bool
    artifact_verified: bool
    delivered_to_parties: bool
    trusted_timestamp: datetime | None = None
    provider_flow_id: str | None = None
    provider_final_verified: bool = False
    physical_original_received: bool = False
    physical_reviewed: bool = False

    def validate(self, issued_sha256, channel, provider_flow_id=None):
        require(self.channel == channel and channel in {"PAPER", "ESIGN"}, "CHANNEL_MISMATCH")
        require(digest_ok(issued_sha256) and self.issued_sha256 == issued_sha256, "ISSUED_DIGEST_MISMATCH")
        require(digest_ok(self.final_sha256) and digest_ok(self.evidence_sha256), "MISSING_ARTIFACT_DIGEST")
        require(self.all_parties_verified and self.artifact_verified, "UNVERIFIED_EVIDENCE")
        require(self.delivered_to_parties, "DELIVERY_NOT_VERIFIED")
        if channel == "ESIGN":
            require(bool(provider_flow_id) and self.provider_flow_id == provider_flow_id, "FLOW_MISMATCH")
            require(self.provider_final_verified, "PROVIDER_NOT_VERIFIED")
            require(self.trusted_timestamp is not None and self.trusted_timestamp.utcoffset() is not None, "MISSING_TRUSTED_TIMESTAMP")
        else:
            require(self.physical_original_received and self.physical_reviewed, "PAPER_ORIGINAL_NOT_REVIEWED")

_ALLOWED = {
    State.DRAFT: {"submit_review": State.REVIEW, "cancel": State.CANCELLED},
    State.REVIEW: {"return_draft": State.DRAFT, "approve": State.APPROVED, "cancel": State.CANCELLED},
    State.APPROVED: {"begin_issue": State.ISSUING, "cancel": State.CANCELLED},
    State.ISSUING: {"confirm_issue": State.AWAITING_SIGNATURE, "confirm_cancel": State.CANCELLED},
    State.AWAITING_SIGNATURE: {"verified_signatures": State.SIGNED_PENDING_ARCHIVE, "confirm_decline": State.DECLINED, "confirm_cancel": State.CANCELLED, "confirm_expiry": State.EXPIRED},
    State.SIGNED_PENDING_ARCHIVE: {"archive": State.ARCHIVED},
}

def transition(state, action, *, channel=None, issued_sha256=None,
               provider_flow_id=None, reviewer_distinct=False,
               issuance_confirmed=False, terminal_confirmed=False,
               signatures_verified=False, evidence=None):
    """Persist result and an audit event atomically; never infer legal effectiveness."""
    state = State(state)
    next_state = _ALLOWED.get(state, {}).get(action)
    require(next_state is not None, "INVALID_TRANSITION")
    if action == "approve":
        require(reviewer_distinct, "SEPARATION_OF_DUTIES_REQUIRED")
    if action == "begin_issue":
        require(channel in {"PAPER","ESIGN"} and digest_ok(issued_sha256), "ISSUANCE_NOT_FROZEN")
    if action == "confirm_issue":
        require(issuance_confirmed and channel in {"PAPER","ESIGN"} and digest_ok(issued_sha256), "ISSUANCE_UNCONFIRMED")
        if channel == "ESIGN":
            require(bool(provider_flow_id), "MISSING_PROVIDER_FLOW")
    if action in {"confirm_cancel","confirm_decline","confirm_expiry"}:
        require(terminal_confirmed, "TERMINAL_STATUS_UNCONFIRMED")
    if action == "verified_signatures":
        require(signatures_verified, "SIGNATURES_UNVERIFIED")
    if action == "archive":
        require(isinstance(evidence, ArchiveEvidence), "EVIDENCE_REQUIRED")
        evidence.validate(issued_sha256, channel, provider_flow_id)
    return next_state
