"""증빙 연결의 정정 이력과 새 준비본을 결속합니다. 저장소·모델은 사용하지 않습니다."""

import unittest
from dataclasses import asdict, replace
from datetime import timedelta

from src.domain.errors import IllegalTransition, InvalidValue
from src.domain.value_objects import tax_handoff_packet as tax
from src.domain.value_objects.approval import canonical_payload_hash

from test.unit.domain import test_tax_handoff_packet_bundle as fixtures


class TaxEvidenceChangeTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.TaxHandoffBundleTests()
        self.links = tuple(
            tax.TaxHandoffEvidenceLink(
                f"link-{kind}",
                "store-1",
                "revision-1",
                kind,
                fixtures.DAY,
                fixtures.DAY,
                "owner-1",
                fixtures.NOW - timedelta(minutes=1),
            )
            for kind in ("purchase", "sales")
        )

    def change(self, **values):
        return tax.TaxHandoffEvidenceLinkChange(
            **(
                {
                    "change_ref": "change-1",
                    "store_id": "store-1",
                    "link_ref": self.links[0].link_ref,
                    "version": 1,
                    "active": False,
                    "reason": "다른 원본을 잘못 연결했습니다",
                    "changed_by": "owner-1",
                    "changed_at": fixtures.NOW,
                }
                | values
            )
        )

    def revision(self, links=None, **values):
        return tax.tax_evidence_revision(
            **(
                {
                    "tenant_id": "tenant-1",
                    "store_id": "store-1",
                    "period_start": fixtures.DAY,
                    "period_end": fixtures.DAY,
                    "links": self.links if links is None else links,
                }
                | values
            )
        )

    def test_withdrawal_and_restore_keep_the_original_and_advance_the_revision(self):
        withdrawn = tax.apply_evidence_link_change(self.links[0], self.change())
        self.assertTrue(self.links[0].active)
        self.assertFalse(withdrawn.active)
        self.assertEqual(withdrawn.version, 1)
        restored = tax.apply_evidence_link_change(
            withdrawn,
            self.change(change_ref="change-2", version=2, active=True),
        )
        self.assertTrue(restored.active)
        self.assertEqual(restored.created_at, self.links[0].created_at)
        self.assertEqual(restored.latest_change.reason, "다른 원본을 잘못 연결했습니다")
        self.assertNotEqual(self.revision(), self.revision((restored, self.links[1])))

    def test_stale_noop_wrong_scope_and_earlier_changes_do_not_apply(self):
        cases = [
            {"version": 2},
            {"active": True},
            {"store_id": "other-store"},
            {"link_ref": "other-link"},
            {"changed_at": fixtures.NOW - timedelta(hours=1)},
        ]
        for values in cases:
            with self.subTest(values=values), self.assertRaises(IllegalTransition):
                tax.apply_evidence_link_change(self.links[0], self.change(**values))
        self.assertTrue(self.links[0].active)
        self.assertEqual(self.links[0].version, 0)

    def test_change_values_are_strict_and_bounded(self):
        cases = [
            {"version": True},
            {"version": 0},
            {"active": "false"},
            {"reason": " "},
            {"reason": "가" * 1001},
            {"changed_at": fixtures.NOW.replace(tzinfo=None)},
        ]
        for values in cases:
            with self.subTest(values=values), self.assertRaises(InvalidValue):
                self.change(**values)

    def test_revision_is_order_independent_and_scoped_without_duplicate_links(self):
        self.assertEqual(self.revision(), self.revision(tuple(reversed(self.links))))
        self.assertNotEqual(self.revision(), self.revision(tenant_id="other-tenant"))
        for links in (
            (self.links[0], self.links[0]),
            (replace(self.links[0], store_id="other"),),
            (replace(self.links[0], period_end=fixtures.DAY + timedelta(days=1)),),
        ):
            with self.subTest(links=links), self.assertRaises(InvalidValue):
                self.revision(links)

    def test_legacy_fingerprint_remains_unchanged_but_any_link_change_requires_a_new_packet(self):
        packet = self.fixture.build()
        expected = canonical_payload_hash(
            {
                "schema": "tax-handoff-packet-v1",
                "packet_ref": packet.packet_ref,
                "tenant_id": packet.tenant_id,
                "store_id": packet.store_id,
                "recipient_ref": packet.recipient_ref,
                "policy_ref": packet.policy_ref,
                "period_start": packet.period_start.isoformat(),
                "period_end": packet.period_end.isoformat(),
                "content_sha256": packet.content_sha256,
                "required_kinds": packet.required_kinds,
                "source_gaps": packet.source_gaps,
                "documents": [asdict(item) for item in packet.documents],
            }
        )
        self.assertEqual(packet.fingerprint, expected)
        tax.assert_packet_evidence_current(packet, self.links)
        changed = tax.apply_evidence_link_change(self.links[0], self.change())
        with self.assertRaises(IllegalTransition):
            tax.assert_packet_evidence_current(packet, (changed, self.links[1]))
        restored = tax.apply_evidence_link_change(
            changed, self.change(change_ref="change-2", version=2, active=True)
        )
        with self.assertRaises(IllegalTransition):
            tax.assert_packet_evidence_current(packet, (restored, self.links[1]))

    def test_restoring_the_same_selection_cannot_revive_an_old_packet_or_approval(self):
        packet = self.fixture.build(evidence_revision=self.revision())
        approval = self.fixture.approve(packet)
        withdrawn = tax.apply_evidence_link_change(self.links[0], self.change())
        restored = tax.apply_evidence_link_change(
            withdrawn, self.change(change_ref="change-2", version=2, active=True)
        )
        links = (restored, self.links[1])
        with self.assertRaises(IllegalTransition):
            tax.assert_packet_evidence_current(packet, links)
        current = self.fixture.build(evidence_revision=self.revision(links))
        tax.assert_packet_evidence_current(current, links)
        with self.assertRaises(IllegalTransition):
            tax.record_owner_handover(
                current,
                approval,
                report_ref="report",
                owner_ref="owner-1",
                expected_fingerprint=current.fingerprint,
                handed_over_at=fixtures.NOW + timedelta(minutes=2),
                now=fixtures.NOW + timedelta(minutes=2),
            )

    def test_the_current_revision_also_checks_the_actual_selected_documents(self):
        packet = self.fixture.build(evidence_revision=self.revision())
        changed = replace(packet, documents=())
        with self.assertRaises(IllegalTransition):
            tax.assert_packet_evidence_current(changed, self.links)

    def test_metadata_guard_checks_changes_without_reading_packet_bytes(self):
        packet = self.fixture.build(evidence_revision=self.revision())
        values = {
            "tenant_id": packet.tenant_id,
            "store_id": packet.store_id,
            "period_start": packet.period_start,
            "period_end": packet.period_end,
            "documents": packet.documents,
            "evidence_revision": packet.evidence_revision,
            "links": self.links,
        }
        tax.assert_evidence_selection_current(**values)
        with self.assertRaises(IllegalTransition):
            tax.assert_evidence_selection_current(**(values | {"documents": ()}))

    def test_new_bundle_manifest_and_fingerprint_bind_the_evidence_revision(self):
        digest = self.revision()
        packet = self.fixture.build(evidence_revision=digest)
        manifest = self.fixture.manifest(packet)
        self.assertEqual(manifest["format"], "tax-handoff-bundle-v2")
        self.assertEqual(manifest["evidence_revision"], digest)
        self.assertEqual(packet.evidence_revision, digest)
        self.assertNotEqual(
            packet.fingerprint, replace(packet, evidence_revision="f" * 64).fingerprint
        )
