"""HTTP 입력부터 자료 재조회까지 확인한다. 영속 포트는 대역이며 PG 인수가 아니다."""

import io
import unittest
import zipfile
from datetime import timedelta
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.application.use_cases.tax_handoff_packets import TaxHandoffPacketService
from src.domain.errors import RateLimited
from src.infrastructure.api import tax_handoff_packets as api
from test.unit.application import test_tax_handoff_packets as fixtures

BASE = "/v1/finance/tax-handoff/packets"
PREPARE = {
    "store_id": fixtures.STORE,
    "packet_ref": fixtures.PACKET,
    "recipient_ref": fixtures.RECIPIENT,
    "period_start": fixtures.DAY.isoformat(),
    "period_end": fixtures.DAY.isoformat(),
}


class TaxHandoffPacketHttpTests(unittest.TestCase):
    def setUp(self):
        self.repository = fixtures.MemoryPackets()
        self.now = fixtures.NOW
        self.service = TaxHandoffPacketService(self.repository, clock=lambda: self.now)
        self.client = self.client_for(self.service)

    def client_for(self, service, *, resolver=None):
        app = FastAPI()
        factory = getattr(api, "create_tax_handoff_packet_router", None)
        if callable(factory):
            app.include_router(
                factory(
                    identity_resolver=resolver
                    or (
                        lambda _: ProductIdentity(
                            fixtures.ACTOR.tenant_id,
                            fixtures.ACTOR.actor_id,
                            "owner",
                            fixtures.STORE,
                        )
                    ),
                    service=service,
                )
            )
        return TestClient(app, headers={"Authorization": "Bearer owner"})

    def prepare(self):
        response = self.client.post(BASE, json=PREPARE)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def approve(self, packet):
        return self.client.post(
            f"{BASE}/{fixtures.PACKET}/approvals",
            json={
                "store_id": fixtures.STORE,
                "approval_ref": fixtures.APPROVAL,
                "expected_fingerprint": packet["fingerprint"],
            },
        )

    def report_body(self, packet):
        return {
            "store_id": fixtures.STORE,
            "approval_ref": fixtures.APPROVAL,
            "report_ref": fixtures.REPORT,
            "expected_fingerprint": packet["fingerprint"],
            "handed_over_at": fixtures.NOW.isoformat(),
        }

    def test_prepare_reload_approve_and_report_keep_distinct_evidence(self):
        packet = self.prepare()
        self.assertFalse(packet["professional_review_done"])
        self.assertFalse(packet["recipient_acknowledged"])
        self.assertEqual(packet["external_effect_count"], 0)
        self.assertNotIn("content", packet)
        loaded = self.client.get(f"{BASE}/{fixtures.PACKET}", params={"store_id": fixtures.STORE})
        self.assertEqual(loaded.status_code, 200, loaded.text)
        self.assertEqual(loaded.json(), packet)
        self.assertEqual(loaded.headers.get("cache-control"), "no-store")
        approval = self.approve(packet)
        self.assertEqual(approval.status_code, 200, approval.text)
        self.assertEqual(approval.json()["approver_ref"], fixtures.ACTOR.actor_id)
        report = self.client.post(
            f"{BASE}/{fixtures.PACKET}/owner-handover-reports", json=self.report_body(packet)
        )
        self.assertEqual(report.status_code, 200, report.text)
        self.assertFalse(report.json()["provider_receipt"])
        self.assertFalse(report.json()["recipient_acknowledged"])
        self.assertFalse(report.json()["professional_review_done"])

    def test_file_endpoint_returns_stored_bytes_after_sources_change(self):
        packet = self.prepare()
        self.repository.changed_source = True
        response = self.client.get(
            f"{BASE}/{fixtures.PACKET}/file", params={"store_id": fixtures.STORE}
        )
        self.assertEqual(response.status_code, 200, response.text)
        key = (fixtures.ACTOR.tenant_id, fixtures.STORE, fixtures.PACKET)
        self.assertEqual(response.content, self.repository.records[key][1].content)
        self.assertEqual(response.headers.get("x-content-sha256"), packet["content_sha256"])
        self.assertEqual(response.headers.get("x-packet-fingerprint"), packet["fingerprint"])
        self.assertEqual(response.headers.get("cache-control"), "no-store")
        self.assertIn("application/zip", response.headers["content-type"])
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            self.assertIn("manifest.json", archive.namelist())
            self.assertIn("summary.csv", archive.namelist())

    def test_all_write_replays_return_original_receipts(self):
        packet = self.prepare()
        self.repository.changed_source = True
        self.assertEqual(self.prepare(), packet)
        approval = self.approve(packet)
        self.assertEqual(approval.status_code, 200, approval.text)
        path = f"{BASE}/{fixtures.PACKET}/owner-handover-reports"
        report = self.client.post(path, json=self.report_body(packet))
        self.assertEqual(report.status_code, 200, report.text)
        self.now += timedelta(minutes=10)
        self.assertEqual(self.approve(packet).json(), approval.json())
        self.assertEqual(
            self.client.post(path, json=self.report_body(packet)).json(), report.json()
        )
        self.assertEqual(
            (
                len(self.repository.records),
                len(self.repository.approvals),
                len(self.repository.reports),
            ),
            (1, 1, 1),
        )

    def test_preparation_never_accepts_client_evidence_author_or_policy(self):
        for name, value in {
            "actor_id": "forged",
            "tenant_id": "another",
            "content": "forged",
            "documents": [],
            "policy_ref": "forged",
            "professional_review_done": True,
        }.items():
            with self.subTest(name=name):
                response = self.client.post(BASE, json=PREPARE | {name: value})
                self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(self.repository.calls, [])

    def test_client_cannot_supply_expiry_recipient_ack_or_expert_review(self):
        packet = self.prepare()
        approval_body = {
            "store_id": fixtures.STORE,
            "approval_ref": fixtures.APPROVAL,
            "expected_fingerprint": packet["fingerprint"],
        }
        response = self.client.post(
            f"{BASE}/{fixtures.PACKET}/approvals",
            json=approval_body
            | {
                "expires_at": "2099-01-01T00:00:00Z",
            },
        )
        self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(self.approve(packet).status_code, 200)
        for name in (
            "owner_ref",
            "reported_at",
            "recipient_acknowledged",
            "professional_review_done",
        ):
            response = self.client.post(
                f"{BASE}/{fixtures.PACKET}/owner-handover-reports",
                json=self.report_body(packet) | {name: True},
            )
            self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(self.repository.reports, {})

    def test_revoked_access_is_checked_on_reads_files_and_retries(self):
        packet = self.prepare()
        self.repository.allow = False
        responses = [
            self.client.post(BASE, json=PREPARE),
            self.client.get(f"{BASE}/{fixtures.PACKET}", params={"store_id": fixtures.STORE}),
            self.client.get(f"{BASE}/{fixtures.PACKET}/file", params={"store_id": fixtures.STORE}),
            self.approve(packet),
            self.client.post(
                f"{BASE}/{fixtures.PACKET}/owner-handover-reports", json=self.report_body(packet)
            ),
        ]
        self.assertEqual([response.status_code for response in responses], [403] * 5)

    def test_wrong_fingerprint_is_a_conflict_and_does_not_create_approval(self):
        packet = self.prepare()
        response = self.client.post(
            f"{BASE}/{fixtures.PACKET}/approvals",
            json={
                "store_id": fixtures.STORE,
                "approval_ref": fixtures.APPROVAL,
                "expected_fingerprint": "f" * 64,
            },
        )
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(self.repository.approvals, {})
        self.assertEqual(packet["packet_ref"], fixtures.PACKET)

    def test_authentication_configuration_and_missing_packet_are_distinct(self):
        self.client.headers.clear()
        self.assertEqual(self.client.post(BASE, json=PREPARE).status_code, 401)
        unconfigured = self.client_for(None)
        self.assertEqual(unconfigured.post(BASE, json=PREPARE).status_code, 503)
        unverified = self.client_for(self.service, resolver=lambda _: object())
        self.assertEqual(unverified.post(BASE, json=PREPARE).status_code, 401)
        client = self.client_for(self.service)
        self.assertEqual(
            client.get(
                f"{BASE}/{fixtures.PACKET}", params={"store_id": fixtures.STORE}
            ).status_code,
            404,
        )

    def test_invalid_dates_and_identifiers_are_rejected_before_storage(self):
        for change in (
            {"period_end": "2026-10-19"},
            {"packet_ref": "invalid"},
            {"period_start": "2026-09-03"},
        ):
            response = self.client.post(BASE, json=PREPARE | change)
            self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(self.repository.calls, [])

    def test_preparation_rate_limit_is_a_retryable_http_response(self):
        with patch.object(
            self.repository, "prepare_packet", side_effect=RateLimited("synthetic limit")
        ):
            response = self.client.post(BASE, json=PREPARE)
        self.assertEqual(response.status_code, 429, response.text)
        self.assertEqual(response.json()["detail"], "tax_packet_rate_limited")

    def test_main_application_registers_the_preparation_route(self):
        from src.infrastructure.api.main import create_app

        app = create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda _: ProductIdentity(
                fixtures.ACTOR.tenant_id, fixtures.ACTOR.actor_id, "owner", fixtures.STORE
            ),
            tax_handoff_packet_service=self.service,
        )
        client = TestClient(app, headers={"Authorization": "Bearer owner"})
        response = client.post(BASE, json=PREPARE)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["packet_ref"], fixtures.PACKET)
