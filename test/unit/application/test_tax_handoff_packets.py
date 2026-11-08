"""원자 저장 포트와 유스케이스의 입력·권한·재전송 경계를 대역으로 확인한다."""

import unittest
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from inspect import Parameter, signature

from src.application.use_cases import tax_handoff_packets as application
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.domain.interfaces import ports
from src.domain.interfaces.ports import TaxHandoffActor
from src.domain.services.tax_handoff_packet import build_packet
from src.domain.value_objects.tax_handoff_packet import approve_packet, record_owner_handover

from test.unit.domain import test_tax_handoff_packet_bundle as bundle_fixtures

STORE = "11111111-1111-4111-8111-111111111111"
PACKET = "22222222-2222-4222-8222-222222222222"
RECIPIENT = "33333333-3333-4333-8333-333333333333"
APPROVAL = "44444444-4444-4444-8444-444444444444"
REPORT = "55555555-5555-4555-8555-555555555555"
NOW = datetime(2026, 10, 18, 3, tzinfo=UTC)
DAY = date(2026, 9, 1)
ACTOR = TaxHandoffActor("tenant-1", "owner-1", "owner", STORE)


class MemoryPackets:
    def __init__(self):
        self.calls = []
        self.records = {}
        self.approvals = {}
        self.reports = {}
        self.allow = True
        self.changed_source = False
        self.return_change = {}
        self.approval_change = {}
        self.report_change = {}

    def authorize(self, method, actor, arguments):
        self.calls.append((method, actor, arguments))
        if not self.allow:
            raise PermissionDenied("current access revoked")

    def prepare_packet(self, actor, **arguments):
        self.authorize("prepare", actor, arguments)
        key = (actor.tenant_id, arguments["store_id"], arguments["packet_ref"])
        request = tuple(arguments[name] for name in ("recipient_ref", "period_start", "period_end"))
        if key in self.records:
            prior_request, packet = self.records[key]
            if prior_request != request:
                raise IllegalTransition("request reference already has different content")
        else:
            fixture = bundle_fixtures.TaxHandoffBundleTests()
            source = replace(fixture.source(), store_id=arguments["store_id"])
            if self.changed_source:
                source = replace(source, fixed_cost=None)
            packet = build_packet(
                source=source,
                packet_ref=arguments["packet_ref"],
                tenant_id=actor.tenant_id,
                recipient_ref=arguments["recipient_ref"],
                policy_ref="policy-1",
                required_kinds=("purchase", "sales"),
                documents=(fixture.document(),),
                now=arguments["prepared_at"],
            )
            self.records[key] = (request, packet)
        return replace(packet, **self.return_change)

    def get_packet(self, actor, **arguments):
        self.authorize("get", actor, arguments)
        key = (actor.tenant_id, arguments["store_id"], arguments["packet_ref"])
        return replace(self.records[key][1], **self.return_change)

    def approve_packet(self, actor, **arguments):
        self.authorize("approve", actor, arguments)
        prior = self.approvals.get(arguments["approval_ref"])
        if prior is not None:
            if (prior.packet_fingerprint, prior.approver_ref) != (
                arguments["expected_fingerprint"],
                actor.actor_id,
            ):
                raise IllegalTransition("approval reference already has different content")
            return replace(prior, **self.approval_change)
        packet = self.records[(actor.tenant_id, arguments["store_id"], arguments["packet_ref"])][1]
        approval = approve_packet(
            packet,
            approval_ref=arguments["approval_ref"],
            approver_ref=actor.actor_id,
            expected_fingerprint=arguments["expected_fingerprint"],
            now=arguments["approved_at"],
            expires_at=arguments["approved_at"] + timedelta(hours=1),
        )
        self.approvals[approval.approval_ref] = approval
        return replace(approval, **self.approval_change)

    def record_owner_handover(self, actor, **arguments):
        self.authorize("report", actor, arguments)
        prior = self.reports.get(arguments["report_ref"])
        if prior is not None:
            if (
                prior.packet_ref,
                prior.approval_ref,
                prior.packet_fingerprint,
                prior.owner_ref,
                prior.handed_over_at,
            ) != (
                arguments["packet_ref"],
                arguments["approval_ref"],
                arguments["expected_fingerprint"],
                actor.actor_id,
                arguments["handed_over_at"],
            ):
                raise IllegalTransition("report reference already has different content")
            return replace(prior, **self.report_change)
        packet = self.records[(actor.tenant_id, arguments["store_id"], arguments["packet_ref"])][1]
        report = record_owner_handover(
            packet,
            self.approvals[arguments["approval_ref"]],
            report_ref=arguments["report_ref"],
            owner_ref=actor.actor_id,
            expected_fingerprint=arguments["expected_fingerprint"],
            handed_over_at=arguments["handed_over_at"],
            now=arguments["reported_at"],
        )
        self.reports[report.report_ref] = report
        return replace(report, **self.report_change)


class TaxHandoffPacketServiceTests(unittest.TestCase):
    def setUp(self):
        self.repository = MemoryPackets()

    def service(self, *, now=NOW):
        factory = getattr(application, "TaxHandoffPacketService", None)
        self.assertTrue(callable(factory), "stored tax packet use case is not implemented")
        return factory(self.repository, clock=lambda: now)

    def prepare(self, service=None, **changes):
        return (service or self.service()).prepare(
            ACTOR,
            **(
                {
                    "store_id": STORE,
                    "packet_ref": PACKET,
                    "recipient_ref": RECIPIENT,
                    "period_start": DAY,
                    "period_end": DAY,
                }
                | changes
            ),
        )

    def approve(self, packet, service=None, **changes):
        return (service or self.service()).approve(
            ACTOR,
            **(
                {
                    "store_id": STORE,
                    "packet_ref": PACKET,
                    "approval_ref": APPROVAL,
                    "expected_fingerprint": packet.fingerprint,
                }
                | changes
            ),
        )

    def test_real_bundle_bytes_survive_preparation_and_reload(self):
        service = self.service()
        packet = self.prepare(service)
        loaded = service.get(ACTOR, store_id=STORE, packet_ref=PACKET)
        self.assertEqual(loaded.content, packet.content)
        self.assertEqual(loaded.fingerprint, packet.fingerprint)
        self.assertEqual(self.repository.calls[0][2]["prepared_at"], NOW)
        self.assertEqual(self.repository.calls[0][1], ACTOR)

    def test_response_loss_replay_returns_original_bytes_after_source_changes(self):
        original = self.prepare()
        self.repository.changed_source = True
        replay = self.prepare(self.service(now=NOW + timedelta(hours=2)))
        self.assertEqual(replay.content, original.content)
        self.assertEqual(replay.prepared_at, original.prepared_at)
        self.assertEqual(len(self.repository.records), 1)

    def test_reusing_a_request_reference_for_another_recipient_is_rejected(self):
        self.prepare()
        with self.assertRaises(IllegalTransition):
            self.prepare(recipient_ref="66666666-6666-4666-8666-666666666666")

    def test_invalid_identifiers_and_periods_never_reach_the_store(self):
        cases = [
            {"store_id": "not-an-id"},
            {"packet_ref": "not-an-id"},
            {"packet_ref": None},
            {"packet_ref": 123},
            {"recipient_ref": "not-an-id"},
            {"period_start": DAY + timedelta(days=1)},
            {"period_start": date(2026, 1, 1)},
            {"period_end": date(2026, 10, 19)},
            {"period_start": NOW},
        ]
        for change in cases:
            with self.subTest(change=change), self.assertRaises(InvalidValue):
                self.prepare(**change)
        self.assertEqual(self.repository.calls, [])

    def test_naive_server_clock_never_reaches_the_store(self):
        packet = self.prepare()
        self.approve(packet)
        count = len(self.repository.calls)
        service = self.service(now=NOW.replace(tzinfo=None))
        with self.assertRaises(InvalidValue):
            self.prepare(service)
        with self.assertRaises(InvalidValue):
            self.approve(packet, service)
        with self.assertRaises(InvalidValue):
            service.report_owner_handover(
                ACTOR,
                store_id=STORE,
                packet_ref=PACKET,
                approval_ref=APPROVAL,
                report_ref=REPORT,
                expected_fingerprint=packet.fingerprint,
                handed_over_at=NOW,
            )
        self.assertEqual(len(self.repository.calls), count)

    def test_every_action_rechecks_current_authority(self):
        packet = self.prepare()
        approval = self.approve(packet)
        service = self.service(now=NOW + timedelta(minutes=1))
        self.repository.allow = False
        actions = [
            lambda: self.prepare(service),
            lambda: service.get(ACTOR, store_id=STORE, packet_ref=PACKET),
            lambda: self.approve(packet, service),
            lambda: service.report_owner_handover(
                ACTOR,
                store_id=STORE,
                packet_ref=PACKET,
                approval_ref=approval.approval_ref,
                report_ref=REPORT,
                expected_fingerprint=packet.fingerprint,
                handed_over_at=NOW,
            ),
        ]
        for action in actions:
            with self.assertRaises(PermissionDenied):
                action()
        self.assertEqual(
            [call[0] for call in self.repository.calls[-4:]],
            ["prepare", "get", "approve", "report"],
        )

    def test_wrong_scope_or_request_returned_by_the_store_is_not_exposed(self):
        self.prepare()
        for change in (
            {"tenant_id": "another"},
            {"store_id": RECIPIENT},
            {"packet_ref": RECIPIENT},
            {"recipient_ref": PACKET},
            {"period_start": DAY - timedelta(days=1)},
        ):
            self.repository.return_change = change
            with (
                self.subTest(change=change),
                self.assertRaises((PermissionDenied, IllegalTransition)),
            ):
                self.prepare()
        self.repository.return_change = {"store_id": RECIPIENT}
        with self.assertRaises((PermissionDenied, IllegalTransition)):
            self.service().get(ACTOR, store_id=STORE, packet_ref=PACKET)

    def test_approval_uses_server_time_and_no_client_expiry(self):
        packet = self.prepare()
        now = NOW + timedelta(minutes=1)
        result = self.approve(packet, self.service(now=now))
        self.assertEqual(result.approved_at, now)
        self.assertEqual(result.approver_ref, ACTOR.actor_id)
        arguments = self.repository.calls[-1][2]
        self.assertNotIn("expires_at", arguments)
        self.assertEqual(arguments["expected_fingerprint"], packet.fingerprint)

    def test_owner_report_binds_the_exact_approval_and_is_not_recipient_evidence(self):
        packet = self.prepare()
        approval = self.approve(packet)
        now = NOW + timedelta(minutes=2)
        handed = NOW + timedelta(minutes=1)
        report = self.service(now=now).report_owner_handover(
            ACTOR,
            store_id=STORE,
            packet_ref=PACKET,
            approval_ref=approval.approval_ref,
            report_ref=REPORT,
            expected_fingerprint=packet.fingerprint,
            handed_over_at=handed,
        )
        self.assertEqual(report.owner_ref, ACTOR.actor_id)
        self.assertEqual(report.reported_at, now)
        self.assertFalse(report.recipient_acknowledged)
        self.assertFalse(report.professional_review_done)

    def test_bad_fingerprint_or_handover_time_does_not_write(self):
        packet = self.prepare()
        self.approve(packet)
        count = len(self.repository.calls)
        for when in (NOW.replace(tzinfo=None), NOW + timedelta(days=1)):
            with self.subTest(when=when), self.assertRaises(InvalidValue):
                self.service().report_owner_handover(
                    ACTOR,
                    store_id=STORE,
                    packet_ref=PACKET,
                    approval_ref=APPROVAL,
                    report_ref=REPORT,
                    expected_fingerprint=packet.fingerprint,
                    handed_over_at=when,
                )
        for fingerprint in ("not-a-digest", None, {}):
            with self.subTest(fingerprint=fingerprint), self.assertRaises(InvalidValue):
                self.approve(packet, expected_fingerprint=fingerprint)
        self.assertEqual(len(self.repository.calls), count)

    def test_identifier_case_does_not_create_a_second_preparation(self):
        reference = "abcdef12-3456-4abc-8def-0123456789ab"
        first = self.prepare(packet_ref=reference.upper())
        second = self.prepare(packet_ref=reference)
        self.assertEqual(first, second)
        self.assertEqual(first.packet_ref, reference)
        self.assertEqual(len(self.repository.records), 1)

    def test_approval_and_report_replays_keep_original_receipts(self):
        packet = self.prepare()
        approval = self.approve(packet)
        later = self.service(now=NOW + timedelta(minutes=10))
        self.assertEqual(self.approve(packet, later), approval)
        arguments = dict(
            store_id=STORE,
            packet_ref=PACKET,
            approval_ref=APPROVAL,
            report_ref=REPORT,
            expected_fingerprint=packet.fingerprint,
            handed_over_at=NOW + timedelta(minutes=1),
        )
        report = self.service(now=NOW + timedelta(minutes=2)).report_owner_handover(
            ACTOR, **arguments
        )
        self.assertEqual(later.report_owner_handover(ACTOR, **arguments), report)
        self.assertEqual(report.reported_at, NOW + timedelta(minutes=2))

    def test_store_receipts_must_match_the_requested_approval_and_handover(self):
        packet = self.prepare()
        approval = self.approve(packet)
        for change in (
            {"approval_ref": RECIPIENT},
            {"packet_fingerprint": "f" * 64},
            {"approver_ref": "other"},
        ):
            self.repository.approval_change = change
            with self.subTest(change=change), self.assertRaises(IllegalTransition):
                self.approve(packet)
        self.repository.approval_change = {}
        service = self.service(now=NOW + timedelta(minutes=2))
        arguments = dict(
            store_id=STORE,
            packet_ref=PACKET,
            approval_ref=approval.approval_ref,
            report_ref=REPORT,
            expected_fingerprint=packet.fingerprint,
            handed_over_at=NOW + timedelta(minutes=1),
        )
        service.report_owner_handover(ACTOR, **arguments)
        for change in (
            {"report_ref": RECIPIENT},
            {"packet_ref": RECIPIENT},
            {"approval_ref": RECIPIENT},
            {"packet_fingerprint": "f" * 64},
            {"owner_ref": "other"},
            {"handed_over_at": NOW},
        ):
            self.repository.report_change = change
            with self.subTest(change=change), self.assertRaises(IllegalTransition):
                service.report_owner_handover(ACTOR, **arguments)

    def test_public_contract_has_atomic_write_methods_and_no_expiry_input(self):
        repository = getattr(ports, "TaxHandoffPacketRepository", None)
        self.assertTrue(repository, "packet repository is not on the public port surface")
        self.assertIs(ports.TaxHandoffActor, TaxHandoffActor)
        for method in ("prepare_packet", "get_packet", "approve_packet", "record_owner_handover"):
            self.assertTrue(callable(getattr(repository, method, None)))
        parameters = signature(repository.approve_packet).parameters
        self.assertNotIn("expires_at", parameters)
        self.assertEqual(parameters["approved_at"].kind, Parameter.KEYWORD_ONLY)
