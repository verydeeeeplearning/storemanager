"""PLAN68 K07: the tick's inbox stage turns receipts into per-case events and recheck moves.

Fakes stand in for the four ports. The stage never reads source values itself; it isolates a
bad receipt, records one event per target case, moves only the cases the user's decision
allows, and waits for a running round instead of advancing it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime

import pytest
from src.application.use_cases.consume_manager_source_events import (
    ConsumeManagerSourceEvents,
)
from src.domain.entities.manager_events import ManagerEventType
from src.domain.entities.source_event_receipt import (
    SourceEventReceipt,
    SourceReceiptStatus,
    quarantine_receipt,
    source_payload_hash,
)
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports.manager_source_events import (
    RoutedSourceTarget,
    TargetRoundState,
)
from src.domain.services.manager_event_mapping import SourceEventTarget
from src.domain.value_objects.manager import CaseLifecycle, CaseOwnerKind

TENANT = "11111111-1111-1111-1111-111111111111"
STORE = "22222222-2222-4222-8222-222222222222"
DAY = date(2026, 10, 5)
CREATED = datetime(2026, 10, 5, 3, 0, tzinfo=UTC)


def _receipt(n: int = 1, source: str = "finance.sales"):
    payload = {"menu_id": "m1", "units_sold": n, "business_date": DAY.isoformat()}
    return SourceEventReceipt(
        tenant_id=TENANT,
        receipt_id=f"77777777-7777-4777-8777-77777777777{n}",
        store_id=STORE,
        source=source,
        source_row_id=f"88888888-8888-4888-8888-88888888888{n}",
        business_date=DAY,
        actor_ref="actor-1",
        payload_hash=source_payload_hash(payload),
        status=SourceReceiptStatus.PENDING,
        claim_generation=0,
        attempts=0,
        lease_owner=None,
        lease_until=None,
        available_at=CREATED,
        outcome=None,
        error_code=None,
        created_at=CREATED,
    )


def _routed(n: int, lifecycle, owner=CaseOwnerKind.AGENT, round_state=TargetRoundState.NONE):
    return RoutedSourceTarget(
        SourceEventTarget(
            case_id=f"33333333-3333-4333-8333-33333333333{n}",
            intent_id=f"99999999-9999-4999-8999-99999999999{n}",
            store_id=STORE,
            business_date=DAY,
            lifecycle=lifecycle,
            owner_kind=owner,
            case_version=3,
            active_commitment_id=(
                "44444444-4444-4444-8444-444444444444"
                if lifecycle is CaseLifecycle.MONITORING
                else None
            ),
        ),
        round_state,
    )


@dataclass
class FakeInbox:
    due: list = field(default_factory=list)
    mismatch: dict = field(default_factory=dict)
    calls: list = field(default_factory=list)

    def claim_due(self, tenant_id, *, owner, lease_seconds, limit, max_attempts):
        self.calls.append(("claim", tenant_id, owner, lease_seconds, limit, max_attempts))
        return list(self.due)

    def source_mismatch(self, receipt):
        return self.mismatch.get(receipt.receipt_id)

    def complete(self, receipt, *, owner, outcome):
        self.calls.append(("complete", receipt.receipt_id, outcome))

    def defer(self, receipt, *, owner, retry_seconds, reason_code):
        self.calls.append(("defer", receipt.receipt_id, retry_seconds, reason_code))

    def quarantine(self, receipt, *, error_code):
        self.calls.append(("quarantine", receipt.receipt_id, error_code))


@dataclass
class FakeTargets:
    by_receipt: dict = field(default_factory=dict)
    fail_for: set = field(default_factory=set)

    def find(self, receipt):
        if receipt.receipt_id in self.fail_for:
            raise RuntimeError("lookup failed")
        return list(self.by_receipt.get(receipt.receipt_id, []))


@dataclass
class FakePublisher:
    events: list = field(default_factory=list)
    ready: bool = True

    def available(self, tenant_id):
        return self.ready

    def publish(self, event):
        self.events.append(event)


@dataclass
class FakeCases:
    calls: list = field(default_factory=list)

    def advance(self, receipt, target):
        self.calls.append(("advance", target.case_id))
        return "advanced"

    def await_data(self, receipt, target):
        self.calls.append(("await", target.case_id))
        return "awaiting"


def _stage(inbox, targets=None, publisher=None, cases=None, **kwargs):
    values = dict(owner="tick-a:1", lease_seconds=60, limit=10, max_attempts=3, retry_seconds=30)
    values.update(kwargs)
    return ConsumeManagerSourceEvents(
        inbox=inbox,
        targets=targets or FakeTargets(),
        publisher=publisher or FakePublisher(),
        cases=cases or FakeCases(),
        **values,
    )


def test_an_empty_inbox_reports_nothing():
    inbox = FakeInbox()
    report = _stage(inbox).run(TENANT)
    assert report.outcomes == () and report.errors == ()
    assert inbox.calls == [("claim", TENANT, "tick-a:1", 60, 10, 3)]


def test_a_receipt_out_of_attempts_is_reported_without_work():
    held = quarantine_receipt(_receipt(), error_code="attempt_limit")
    inbox, publisher = FakeInbox(due=[held]), FakePublisher()
    report = _stage(inbox, publisher=publisher).run(TENANT)
    assert held.status is SourceReceiptStatus.QUARANTINED
    assert report.outcomes == ((held.receipt_id, "attempt_limit"),)
    assert publisher.events == [] and [c for c in inbox.calls if c[0] != "claim"] == []


def test_an_unsupported_or_mismatched_receipt_is_quarantined_and_the_next_one_runs():
    unknown, changed, fine = _receipt(1, "finance.unknown"), _receipt(2), _receipt(3)
    inbox = FakeInbox(
        due=[unknown, changed, fine], mismatch={changed.receipt_id: "payload_hash_mismatch"}
    )
    report = _stage(inbox).run(TENANT)
    assert ("quarantine", unknown.receipt_id, "unsupported_source") in inbox.calls
    assert ("quarantine", changed.receipt_id, "payload_hash_mismatch") in inbox.calls
    assert ("complete", fine.receipt_id, "no_target") in inbox.calls
    assert dict(report.outcomes) == {
        unknown.receipt_id: "unsupported_source",
        changed.receipt_id: "payload_hash_mismatch",
        fine.receipt_id: "no_target",
    }


def test_each_target_gets_one_event_and_the_allowed_move():
    receipt = _receipt()
    routed = [
        _routed(1, CaseLifecycle.MONITORING, owner=CaseOwnerKind.OWNER),
        _routed(2, CaseLifecycle.DETECTED),
        _routed(3, CaseLifecycle.NEEDS_TAKEOVER, owner=CaseOwnerKind.OWNER),
        _routed(4, CaseLifecycle.ASSESSING, owner=CaseOwnerKind.OWNER),
        _routed(5, CaseLifecycle.MONITORING, round_state=TargetRoundState.ATTENTION),
    ]
    inbox, publisher, cases = FakeInbox(due=[receipt]), FakePublisher(), FakeCases()
    report = _stage(inbox, FakeTargets({receipt.receipt_id: routed}), publisher, cases).run(TENANT)

    assert [e.correlation_ref for e in publisher.events] == [
        f"intent_draft:{r.target.intent_id}" for r in routed
    ]
    assert {e.event_type for e in publisher.events} == {ManagerEventType.SOURCE_FACT_CHANGED}
    assert len({e.source_event_id for e in publisher.events}) == 5
    assert cases.calls == [
        ("advance", routed[0].target.case_id),
        ("await", routed[1].target.case_id),
    ]
    assert ("complete", receipt.receipt_id, "applied") in inbox.calls
    assert report.outcomes == ((receipt.receipt_id, "applied"),)


def test_a_running_round_defers_the_receipt_after_recording_the_events():
    receipt = _receipt()
    routed = [
        _routed(1, CaseLifecycle.MONITORING, round_state=TargetRoundState.IN_PROGRESS),
        _routed(2, CaseLifecycle.DETECTED),
    ]
    inbox, publisher, cases = FakeInbox(due=[receipt]), FakePublisher(), FakeCases()
    report = _stage(inbox, FakeTargets({receipt.receipt_id: routed}), publisher, cases).run(TENANT)
    assert len(publisher.events) == 2
    assert cases.calls == [("await", routed[1].target.case_id)]
    assert ("defer", receipt.receipt_id, 30, "target_round_in_progress") in inbox.calls
    assert not [c for c in inbox.calls if c[0] == "complete"]
    assert report.outcomes == ((receipt.receipt_id, "target_round_in_progress"),)


def test_a_round_that_starts_just_before_the_move_also_defers():
    class RoundStarted(FakeCases):
        def advance(self, receipt, target):
            self.calls.append(("advance", target.case_id))
            return "target_round_in_progress"

    receipt = _receipt()
    routed = [_routed(1, CaseLifecycle.MONITORING)]
    inbox = FakeInbox(due=[receipt])
    report = _stage(inbox, FakeTargets({receipt.receipt_id: routed}), cases=RoundStarted()).run(
        TENANT
    )
    assert ("defer", receipt.receipt_id, 30, "target_round_in_progress") in inbox.calls
    assert report.outcomes == ((receipt.receipt_id, "target_round_in_progress"),)


def test_a_case_that_changed_before_the_switch_defers_for_a_new_lookup():
    class Changed(FakeCases):
        def await_data(self, receipt, target):
            self.calls.append(("await", target.case_id))
            return "target_changed"

    receipt = _receipt()
    routed = [_routed(1, CaseLifecycle.DETECTED), _routed(2, CaseLifecycle.MONITORING)]
    inbox, cases = FakeInbox(due=[receipt]), Changed()
    report = _stage(inbox, FakeTargets({receipt.receipt_id: routed}), cases=cases).run(TENANT)
    assert cases.calls == [
        ("await", routed[0].target.case_id),
        ("advance", routed[1].target.case_id),
    ]
    assert ("defer", receipt.receipt_id, 30, "target_changed") in inbox.calls
    assert report.outcomes == ((receipt.receipt_id, "target_changed"),)


def test_a_failing_receipt_is_reported_and_does_not_stop_the_pass():
    broken, fine = _receipt(1), _receipt(2)
    inbox = FakeInbox(due=[broken, fine])
    report = _stage(inbox, FakeTargets(fail_for={broken.receipt_id})).run(TENANT)
    assert report.errors == ((broken.receipt_id, "RuntimeError"),)
    assert report.outcomes == ((fine.receipt_id, "no_target"),)
    assert not [c for c in inbox.calls if c[0] != "claim" and c[1] == broken.receipt_id]


def test_without_a_service_principal_no_receipt_is_claimed():
    inbox = FakeInbox(due=[_receipt()])
    report = _stage(inbox, publisher=FakePublisher(ready=False)).run(TENANT)
    assert report.outcomes == ((TENANT, "service_principal_missing"),) and report.errors == ()
    assert inbox.calls == []


@pytest.mark.parametrize(
    "changes",
    [{"owner": " "}, {"limit": 0}, {"lease_seconds": 0}, {"max_attempts": 0}, {"retry_seconds": 0}],
)
def test_the_stage_settings_are_bounded(changes):
    with pytest.raises(InvalidValue):
        _stage(FakeInbox(), **changes)
