import unittest
from datetime import datetime, timezone
from domains.workforce.contracts.lifecycle import State, transition, ArchiveEvidence, ContractPolicyError

H = "a"*64
F = "b"*64
E = "c"*64

class LifecycleTests(unittest.TestCase):
    def test_review_and_issue(self):
        self.assertEqual(transition(State.DRAFT,"submit_review"),State.REVIEW)
        with self.assertRaisesRegex(ContractPolicyError,"SEPARATION"):
            transition(State.REVIEW,"approve")
        self.assertEqual(transition(State.REVIEW,"approve",reviewer_distinct=True),State.APPROVED)
        self.assertEqual(transition(State.APPROVED,"begin_issue",channel="ESIGN",issued_sha256=H),State.ISSUING)
        with self.assertRaisesRegex(ContractPolicyError,"MISSING_PROVIDER_FLOW"):
            transition(State.ISSUING,"confirm_issue",channel="ESIGN",issued_sha256=H,issuance_confirmed=True)
        self.assertEqual(transition(State.ISSUING,"confirm_issue",channel="ESIGN",issued_sha256=H,issuance_confirmed=True,provider_flow_id="synthetic-flow"),State.AWAITING_SIGNATURE)
    def test_no_client_success_or_cancel(self):
        with self.assertRaisesRegex(ContractPolicyError,"SIGNATURES_UNVERIFIED"):
            transition(State.AWAITING_SIGNATURE,"verified_signatures")
        with self.assertRaisesRegex(ContractPolicyError,"TERMINAL_STATUS_UNCONFIRMED"):
            transition(State.AWAITING_SIGNATURE,"confirm_cancel")
    def test_archive_esign(self):
        e=ArchiveEvidence("ESIGN",H,F,E,True,True,True,datetime.now(timezone.utc),"synthetic-flow",True)
        self.assertEqual(transition(State.SIGNED_PENDING_ARCHIVE,"archive",channel="ESIGN",issued_sha256=H,provider_flow_id="synthetic-flow",evidence=e),State.ARCHIVED)
        with self.assertRaisesRegex(ContractPolicyError,"FLOW_MISMATCH"):
            transition(State.SIGNED_PENDING_ARCHIVE,"archive",channel="ESIGN",issued_sha256=H,provider_flow_id="other",evidence=e)
        with self.assertRaisesRegex(ContractPolicyError,"ISSUED_DIGEST_MISMATCH"):
            transition(State.SIGNED_PENDING_ARCHIVE,"archive",channel="ESIGN",issued_sha256=F,provider_flow_id="synthetic-flow",evidence=e)
        with self.assertRaisesRegex(ContractPolicyError,"INVALID_TRANSITION"):
            transition(State.ARCHIVED,"cancel")
    def test_paper_requires_original(self):
        e=ArchiveEvidence("PAPER",H,F,E,True,True,True)
        with self.assertRaisesRegex(ContractPolicyError,"PAPER_ORIGINAL"):
            transition(State.SIGNED_PENDING_ARCHIVE,"archive",channel="PAPER",issued_sha256=H,evidence=e)
        e=ArchiveEvidence("PAPER",H,F,E,True,True,True,physical_original_received=True,physical_reviewed=True)
        self.assertEqual(transition(State.SIGNED_PENDING_ARCHIVE,"archive",channel="PAPER",issued_sha256=H,evidence=e),State.ARCHIVED)

if __name__=="__main__":
    unittest.main()
