"""증빙 연결 정정의 HTTP·서버 작성자·재전송·거절을 대역 포트로 검증합니다."""

import unittest
from datetime import timedelta

from src.application.use_cases.tax_handoff_packets import TaxHandoffPacketService
from src.domain.errors import IllegalTransition
from src.domain.value_objects import tax_handoff_packet as tax
from test.unit.api import test_tax_handoff_packets_contract as http_fixtures
from test.unit.application import test_tax_handoff_packets as fixtures

LINK = "88888888-8888-4888-8888-888888888888"
CHANGE = "99999999-9999-4999-8999-999999999999"
RESTORE = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
BASE = f"/v1/finance/tax-handoff/evidence-links/{LINK}/changes"


class MemoryEvidenceChanges(fixtures.MemoryPackets):
    def __init__(self):
        super().__init__()
        self.link = tax.TaxHandoffEvidenceLink(
            LINK,
            fixtures.STORE,
            "revision-1",
            "sales",
            fixtures.DAY,
            fixtures.DAY,
            "original-owner",
            fixtures.NOW - timedelta(minutes=1),
        )
        self.changes = {}

    def save_evidence_link_change(self, actor, change):
        self.authorize("evidence_change", actor, {"change": change})
        prior = self.changes.get(change.change_ref)
        if prior is not None:
            keys = ("store_id", "link_ref", "version", "active", "reason")
            if any(getattr(prior, key) != getattr(change, key) for key in keys):
                raise IllegalTransition("change reference reused")
            return prior
        self.link = tax.apply_evidence_link_change(self.link, change)
        self.changes[change.change_ref] = change
        return change


class TaxEvidenceChangesHttpTests(unittest.TestCase):
    def setUp(self):
        self.repository = MemoryEvidenceChanges()
        self.service = TaxHandoffPacketService(self.repository, clock=lambda: fixtures.NOW)
        self.client = http_fixtures.TaxHandoffPacketHttpTests().client_for(self.service)

    def body(self, **values):
        return {
            "store_id": fixtures.STORE,
            "change_ref": CHANGE,
            "expected_version": 0,
            "active": False,
            "reason": "잘못 연결한 증빙입니다",
        } | values

    def test_normal_withdrawal_uses_the_server_actor_and_time(self):
        response = self.client.post(BASE, json=self.body())
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["link_ref"], LINK)
        self.assertEqual(response.json()["changed_by"], fixtures.ACTOR.actor_id)
        self.assertEqual(response.json()["version"], 1)
        self.assertFalse(response.json()["active"])
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_old_retry_returns_its_original_event_without_reapplying_it_after_restore(self):
        first = self.client.post(BASE, json=self.body())
        self.assertEqual(first.status_code, 200, first.text)
        restored = self.client.post(
            BASE, json=self.body(change_ref=RESTORE, expected_version=1, active=True)
        )
        self.assertEqual(restored.status_code, 200, restored.text)
        replay = self.client.post(BASE, json=self.body())
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual(replay.json(), first.json())
        self.assertTrue(self.repository.link.active)
        self.assertEqual(self.repository.link.version, 2)

    def test_stale_change_and_current_permission_denial_do_not_replay_an_effect(self):
        self.assertEqual(self.client.post(BASE, json=self.body()).status_code, 200)
        stale = self.client.post(BASE, json=self.body(change_ref=RESTORE, active=True))
        self.assertEqual(stale.status_code, 409, stale.text)
        self.repository.allow = False
        self.assertEqual(self.client.post(BASE, json=self.body()).status_code, 403)
        self.assertFalse(self.repository.link.active)
        self.assertEqual(len(self.repository.changes), 1)

    def test_authority_fields_and_coerced_state_or_version_are_rejected_before_the_port(self):
        for values in (
            {"changed_by": "forged"},
            {"changed_at": fixtures.NOW.isoformat()},
            {"expected_version": True},
            {"active": "false"},
            {"expected_version": -1},
        ):
            with self.subTest(values=values):
                response = self.client.post(BASE, json=self.body(**values))
                self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(self.repository.calls, [])
