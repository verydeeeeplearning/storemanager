"""F027 자료 바꿔치기·누락·만료와 전달/검토 혼동을 차단하는 순수 계약."""

import unittest
from dataclasses import FrozenInstanceError, replace
from datetime import UTC, date, datetime, timedelta
from inspect import signature

from src.domain.errors import IllegalTransition, InvalidValue
from src.domain.value_objects import tax_handoff_packet as packets

NOW = datetime(2026, 10, 18, 3, tzinfo=UTC)


class TaxHandoffPacketTests(unittest.TestCase):
    def evidence(self, **overrides):
        factory = getattr(packets, "DocumentEvidence", None)
        self.assertTrue(callable(factory), "F027 evidence contract is not implemented")
        values = {
            "document_ref": "doc-1",
            "revision_ref": "revision-1",
            "original_sha256": "a" * 64,
            "manifest_sha256": "b" * 64,
            "kind_keys": ("sales",),
        }
        return factory(**(values | overrides))

    def packet(self, **overrides):
        factory = getattr(packets, "prepare_packet", None)
        self.assertTrue(callable(factory), "F027 immutable packet contract is not implemented")
        values = {
            "packet_ref": "packet-1",
            "tenant_id": "tenant-1",
            "store_id": "store-1",
            "recipient_ref": "recipient-1",
            "policy_ref": "evidence-policy-1",
            "period_start": date(2026, 9, 1),
            "period_end": date(2026, 9, 30),
            "content": b"immutable CSV bytes",
            "required_kinds": ("sales",),
            "documents": (self.evidence(),),
            "now": NOW,
        }
        return factory(**(values | overrides))

    def approval(self, packet=None, **overrides):
        packet = packet or self.packet()
        return packets.approve_packet(
            packet,
            **(
                {
                    "approval_ref": "approval-1",
                    "approver_ref": "owner-1",
                    "expected_fingerprint": packet.fingerprint,
                    "now": NOW + timedelta(minutes=1),
                    "expires_at": NOW + timedelta(hours=1),
                }
                | overrides
            ),
        )

    def report(self, packet, approval, **overrides):
        return packets.record_owner_handover(
            packet,
            approval,
            **(
                {
                    "report_ref": "owner-report-1",
                    "owner_ref": "owner-1",
                    "expected_fingerprint": packet.fingerprint,
                    "handed_over_at": NOW + timedelta(minutes=2),
                    "now": NOW + timedelta(minutes=3),
                }
                | overrides
            ),
        )

    def test_prepared_bytes_and_manifest_are_immutable(self):
        packet = self.packet()
        self.assertEqual(packet.content, b"immutable CSV bytes")
        self.assertEqual(len(packet.fingerprint), 64)
        with self.assertRaises(FrozenInstanceError):
            packet.recipient_ref = "other"
        with self.assertRaises(InvalidValue):
            self.packet(content=bytearray(b"mutable"))

    def test_fingerprint_binds_scope_recipient_bytes_and_original_revision(self):
        packet = self.packet()
        variants = (
            {"store_id": "other-store"},
            {"tenant_id": "other-tenant"},
            {"recipient_ref": "other-recipient"},
            {"content": b"changed CSV"},
            {"policy_ref": "evidence-policy-2"},
            {"documents": (self.evidence(revision_ref="revision-2"),)},
        )
        for change in variants:
            with self.subTest(change=change):
                self.assertNotEqual(packet.fingerprint, self.packet(**change).fingerprint)

    def test_missing_required_evidence_blocks_approval(self):
        packet = self.packet(required_kinds=("sales", "purchase"))
        self.assertEqual(packet.missing_kinds, ("purchase",))
        with self.assertRaises(IllegalTransition):
            self.approval(packet)

    def test_duplicate_document_revisions_are_rejected(self):
        with self.assertRaises(InvalidValue):
            self.packet(documents=(self.evidence(), self.evidence(revision_ref="revision-2")))

    def test_canonical_order_does_not_change_approval_target(self):
        first = self.evidence()
        second = self.evidence(document_ref="doc-2", kind_keys=("purchase",))
        left = self.packet(documents=(first, second), required_kinds=("sales", "purchase"))
        right = self.packet(documents=(second, first), required_kinds=("purchase", "sales"))
        self.assertEqual(left.fingerprint, right.fingerprint)

    def test_approval_rejects_a_stale_displayed_fingerprint(self):
        with self.assertRaises(IllegalTransition):
            self.approval(expected_fingerprint="f" * 64)

    def test_changed_recipient_or_file_cannot_reuse_approval(self):
        original = self.packet()
        approval = self.approval(original)
        for change in ({"recipient_ref": "other"}, {"content": b"replacement CSV"}):
            with self.subTest(change=change), self.assertRaises(IllegalTransition):
                self.report(self.packet(**change), approval)

    def test_expired_approval_cannot_be_revived_by_backdating_handover(self):
        packet = self.packet()
        with self.assertRaises(IllegalTransition):
            self.report(packet, self.approval(packet), now=NOW + timedelta(hours=1))

    def test_handover_is_only_the_owner_report_not_recipient_or_expert_evidence(self):
        packet = self.packet()
        report = self.report(packet, self.approval(packet))
        self.assertEqual(report.packet_fingerprint, packet.fingerprint)
        self.assertFalse(report.provider_receipt)
        self.assertFalse(report.recipient_acknowledged)
        self.assertFalse(report.professional_review_done)
        self.assertEqual(report.external_effect_count, 0)

    def test_time_order_and_timezone_are_required(self):
        packet = self.packet()
        for moment in (NOW - timedelta(seconds=1), NOW.replace(tzinfo=None)):
            with self.subTest(moment=moment), self.assertRaises((InvalidValue, IllegalTransition)):
                self.approval(packet, now=moment)
        for moment in (NOW, NOW + timedelta(days=1)):
            with self.subTest(moment=moment), self.assertRaises((InvalidValue, IllegalTransition)):
                self.report(packet, self.approval(packet), handed_over_at=moment)

    def test_future_period_and_invalid_hash_are_rejected(self):
        with self.assertRaises(InvalidValue):
            self.packet(period_end=date(2026, 10, 19))
        with self.assertRaises(InvalidValue):
            self.evidence(original_sha256="not-a-digest")

    def test_approval_validity_cannot_end_at_or_before_approval(self):
        for end in (NOW, NOW + timedelta(minutes=1)):
            with self.subTest(end=end), self.assertRaises(InvalidValue):
                self.approval(expires_at=end)

    def test_approval_references_are_canonical(self):
        approval = self.approval(approval_ref=" approval-1 ", approver_ref=" owner-1 ")
        self.assertEqual(approval.approval_ref, "approval-1")
        self.assertEqual(approval.approver_ref, "owner-1")

    def test_receipt_constructor_rejects_invalid_digest_and_reversed_time(self):
        packet = self.packet()
        report = self.report(packet, self.approval(packet))
        for change in ({"packet_fingerprint": "not-a-digest"}, {"reported_at": NOW}):
            with self.subTest(change=change), self.assertRaises(InvalidValue):
                replace(report, **change)

    def test_approval_cannot_precede_the_packet_preparation_it_reports(self):
        packet = self.packet()
        approval = self.approval(packet)
        future_snapshot = replace(packet, prepared_at=NOW + timedelta(days=1))
        with self.assertRaises(IllegalTransition):
            self.report(future_snapshot, approval)

    def test_financial_source_gaps_block_approval_even_when_documents_cover_all_kinds(self):
        self.assertIn("source_gaps", signature(packets.prepare_packet).parameters)
        packet = self.packet(source_gaps=("no_sales_day:2026-09-01",))
        self.assertEqual(packet.missing_kinds, ())
        with self.assertRaises(IllegalTransition):
            self.approval(packet)

    def test_a_changed_source_gap_invalidates_an_earlier_approval(self):
        self.assertIn("source_gaps", signature(packets.prepare_packet).parameters)
        packet = self.packet()
        changed = self.packet(source_gaps=("partial_day:2026-09-01",))
        self.assertNotEqual(packet.fingerprint, changed.fingerprint)
        with self.assertRaises(IllegalTransition):
            self.report(changed, self.approval(packet))
