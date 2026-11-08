"""CSV 전체·원본 바이트·수신자·누락을 같은 자료 묶음에 결속한다."""

import codecs
import io
import json
import unittest
import zipfile
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from unittest.mock import patch

from src.domain.errors import IllegalTransition, InvalidValue
from src.domain.services import tax_handoff_packet as bundles
from src.domain.services.tax_handoff import (
    DayFigures,
    FixedCostSetting,
    HandoffInput,
    MenuFigure,
    PurchaseFigure,
    build_handoff,
    render_csv,
)
from src.domain.value_objects.tax_handoff_packet import DocumentEvidence, approve_packet

NOW = datetime(2026, 10, 18, 3, tzinfo=UTC)
DAY = date(2026, 9, 1)


class TaxHandoffBundleTests(unittest.TestCase):
    def source(self):
        menu = MenuFigure("coffee", "커피", 2, 9000, 2000, 1000, ("sales:1",))
        day = DayFigures(DAY, "complete", (menu,), (), 9000, 0)
        purchase = PurchaseFigure(DAY, "supplier-1", "beans", "bag", 1, 3000, "received", "in-1")
        return HandoffInput(
            "store-1", DAY, DAY, (day,), (purchase,), FixedCostSetting(300_000, 30, DAY)
        )

    def document(self, *, ref="document-1", content=b"%PDF-original", extension="pdf", **changes):
        factory = bundles.OriginalDocument
        evidence = DocumentEvidence(
            ref, "revision-1", sha256(content).hexdigest(), "b" * 64, ("purchase", "sales")
        )
        return factory(
            **({"evidence": evidence, "content": content, "extension": extension} | changes)
        )

    def build(self, **changes):
        factory = bundles.build_packet
        values = {
            "source": self.source(),
            "packet_ref": "packet-1",
            "tenant_id": "tenant-1",
            "recipient_ref": "recipient-1",
            "policy_ref": "policy-1",
            "required_kinds": ("sales", "purchase"),
            "documents": (self.document(),),
            "now": NOW,
        }
        return factory(**(values | changes))

    def approve(self, packet):
        return approve_packet(
            packet,
            approval_ref="approval-1",
            approver_ref="owner-1",
            expected_fingerprint=packet.fingerprint,
            now=NOW + timedelta(minutes=1),
            expires_at=NOW + timedelta(hours=1),
        )

    def manifest(self, packet):
        with zipfile.ZipFile(io.BytesIO(packet.content)) as archive:
            return json.loads(archive.read("manifest.json"))

    def test_summary_and_original_bytes_are_bound_in_one_archive(self):
        original = self.document()
        packet = self.build(documents=(original,))
        with zipfile.ZipFile(io.BytesIO(packet.content)) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            summary = archive.read("summary.csv")
            self.assertEqual(
                summary, codecs.BOM_UTF8 + render_csv(build_handoff(self.source())).encode()
            )
            self.assertEqual(manifest["summary_sha256"], sha256(summary).hexdigest())
            entry = manifest["documents"][0]
            self.assertIn(entry["archive_path"], archive.namelist())
            self.assertEqual(archive.read(entry["archive_path"]), original.content)
            self.assertEqual(entry["original_sha256"], original.evidence.original_sha256)
            self.assertEqual(entry["manifest_sha256"], original.evidence.manifest_sha256)
            self.assertEqual(
                set(archive.namelist()), {"manifest.json", "summary.csv", entry["archive_path"]}
            )
        self.assertEqual(packet.content_sha256, sha256(packet.content).hexdigest())
        self.assertEqual(packet.source_gaps, ())
        self.approve(packet)

    def test_archive_and_fingerprint_are_stable_across_order_and_wall_clock(self):
        a = self.document()
        b = self.document(ref="document-2", content=b"other-original")
        left = self.build(documents=(a, b), required_kinds=("purchase", "sales"))
        right = self.build(documents=(b, a), now=NOW + timedelta(hours=2))
        self.assertEqual(left.content, right.content)
        self.assertEqual(left.fingerprint, right.fingerprint)

    def test_manifest_binds_scope_period_recipient_and_policy(self):
        packet = self.build()
        manifest = self.manifest(packet)
        for field in ("packet_ref", "tenant_id", "store_id", "recipient_ref", "policy_ref"):
            self.assertEqual(manifest[field], getattr(packet, field))
        self.assertEqual(manifest["period_start"], DAY.isoformat())
        self.assertEqual(manifest["period_end"], DAY.isoformat())
        for change in (
            {"recipient_ref": "another"},
            {"tenant_id": "another"},
            {"policy_ref": "new"},
        ):
            with self.subTest(change=change):
                self.assertNotEqual(packet.content_sha256, self.build(**change).content_sha256)

    def test_document_and_financial_gaps_cannot_be_conflated(self):
        missing = self.build(documents=())
        self.assertEqual(missing.missing_kinds, ("purchase", "sales"))
        self.assertEqual(self.manifest(missing)["missing_kinds"], ["purchase", "sales"])
        with self.assertRaises(IllegalTransition):
            self.approve(missing)
        source = replace(self.source(), fixed_cost=None)
        partial = self.build(source=source)
        self.assertEqual(partial.missing_kinds, ())
        self.assertIn("fixed_cost_not_set", partial.source_gaps)
        self.assertIn("fixed_cost_not_set", self.manifest(partial)["source_gaps"])
        with self.assertRaises(IllegalTransition):
            self.approve(partial)

    def test_original_hash_mismatch_and_mutable_content_are_rejected(self):
        original = self.document()
        for content in (b"changed", bytearray(b"%PDF-original")):
            with self.subTest(content=content), self.assertRaises(InvalidValue):
                replace(original, content=content)

    def test_original_extensions_cannot_introduce_archive_paths(self):
        for extension in ("../pdf", "pdf/../other", "", "pdf\\file", "x" * 11):
            with self.subTest(extension=extension), self.assertRaises(InvalidValue):
                self.document(extension=extension)

    def test_document_ids_are_metadata_and_never_archive_paths(self):
        original = self.document(ref="../../outside")
        packet = self.build(documents=(original,))
        with zipfile.ZipFile(io.BytesIO(packet.content)) as archive:
            self.assertTrue(
                all(".." not in name and not name.startswith("/") for name in archive.namelist())
            )
        self.assertEqual(self.manifest(packet)["documents"][0]["document_ref"], "../../outside")

    def test_archive_size_boundary_refuses_to_truncate(self):
        packet = self.build()
        with patch.object(bundles, "MAX_PACKET_BYTES", len(packet.content)):
            self.assertEqual(self.build().content, packet.content)
        with patch.object(bundles, "MAX_PACKET_BYTES", len(packet.content) - 1):
            with self.assertRaises(InvalidValue):
                self.build()

    def test_oversized_content_is_rejected_before_archive_construction(self):
        with (
            patch.object(bundles, "MAX_PACKET_BYTES", 1, create=True),
            patch.object(
                zipfile, "ZipFile", side_effect=AssertionError("oversized packet reached ZIP")
            ),
        ):
            with self.assertRaises(InvalidValue):
                self.build()

    def test_summary_keeps_more_than_the_preview_row_limit(self):
        menus = tuple(MenuFigure(str(i), f"메뉴 {i}", 1, 1000, 100, 10) for i in range(250))
        day = DayFigures(DAY, "complete", menus, (), 250_000, 0)
        source = replace(self.source(), days=(day,))
        packet = self.build(source=source)
        handoff = build_handoff(source)
        self.assertGreater(len(handoff.rows), 200)
        with zipfile.ZipFile(io.BytesIO(packet.content)) as archive:
            self.assertEqual(
                archive.read("summary.csv"), codecs.BOM_UTF8 + render_csv(handoff).encode()
            )
