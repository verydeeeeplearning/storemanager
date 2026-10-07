"""PLAN68 rounds 4.2: the child enters monitoring and copies the frozen plan as its head.

The round copies the plan decision frozen at acceptance (D1). A recheck plan keeps its
reviewed interval from the round time (D2), and the copy cites only the child, the accepted
review and the round record (D3).
"""

from dataclasses import fields, replace
from datetime import date, timedelta
from uuid import UUID, uuid5

import pytest
from src.domain.entities.manager_next_action import (
    ManagerActionBasis,
    NextActionKind,
    NextActionSubjectKind,
)
from src.domain.entities.manager_responsibility_decision import (
    ManagerResponsibilityRoundDecision,
)
from src.domain.errors import IllegalTransition, InvalidValue
from src.domain.services.manager_responsibility_round import (
    ROUND_FIRST_RECHECK_DELAY,
    monitor_round_case,
    open_round_case,
    round_case_next_check_at,
    round_head_decision,
)
from src.domain.value_objects.manager import CaseLifecycle

from test.unit.domain.test_manager_recurring_acceptance_contracts import round_plan, snapshot
from test.unit.domain.test_manager_responsibility_round import plan

#: Fields the copy sets for the child; every other field is the frozen plan's own value.
COPY_FIELDS = {
    "decision_id",
    "subject_kind",
    "subject_id",
    "subject_version",
    "decision_version",
    "created_at",
    "supersedes_decision_id",
    "confidence_basis",
    "expected_result_ref",
    "arguments_ref",
    "wait_condition_ref",
    "basis",
    "next_check_at",
    "round_handoff_ref",
}


def recheck_plan(interval=timedelta(hours=2)):
    created = round_plan().created_at
    return round_plan(
        action_kind=NextActionKind.RECHECK,
        tool_name=None,
        arguments_ref=None,
        arguments_hash=None,
        next_check_at=created + interval,
    )


def frozen(plan_decision=None):
    return snapshot(round_plan=plan_decision or round_plan(), business_date=date(2026, 10, 7))


def child(value, *, minutes=2):
    """A round of `value` and its detected child, opened inside the reviewed slot."""
    start = value.reviewed_payload.schedule.starts_at
    found = plan(value, at=start + timedelta(minutes=1))
    opened = start + timedelta(minutes=minutes)
    case = open_round_case(found, value, opened_at=opened, actor_ref="run:round-one").case
    return found, case, opened


def monitoring(value):
    found, case, opened = child(value)
    next_check = round_case_next_check_at(value, now=opened)
    change = monitor_round_case(
        case, found, next_check_at=next_check, occurred_at=opened, actor_ref="run:round-one"
    )
    return found, change.case, opened


def basis(found, case, value, at):
    return (
        ManagerActionBasis(
            f"manager-case:{case.case_id}",
            case.version,
            case.freshness.observed_at,
            case.freshness.stale_after,
        ),
        ManagerActionBasis(
            f"manager-accepted-responsibility:{value.snapshot_id}",
            1,
            value.accepted_at,
            value.expires_at,
        ),
        ManagerActionBasis(
            f"manager-responsibility-round:{found.round_id}", 1, at, value.expires_at
        ),
    )


def head(value):
    found, case, opened = monitoring(value)
    return (
        found,
        case,
        round_head_decision(
            found, value, case=case, basis=basis(found, case, value, opened), now=opened
        ),
    )


def test_the_child_enters_monitoring_changing_only_its_lifecycle_and_next_check():
    value = frozen()
    found, case, opened = child(value)
    next_check = opened + timedelta(minutes=5)
    change = monitor_round_case(
        case, found, next_check_at=next_check, occurred_at=opened, actor_ref="run:round-one"
    )
    moved = change.case
    assert moved.lifecycle is CaseLifecycle.MONITORING and moved.version == case.version + 1
    assert moved.next_check_at == next_check and moved.updated_at == opened
    # 0151 lets a detected agent case change only these columns on its way to monitoring.
    unchanged = {"lifecycle", "next_check_at", "version", "updated_at", "evidence_refs"}
    for name in {f.name for f in fields(case)} - unchanged:
        assert getattr(moved, name) == getattr(case, name), name
    assert set(moved.evidence_refs) == set(case.evidence_refs)
    event = change.event
    assert event.event_type == "case.round_monitoring_started"
    assert event.idempotency_key == f"{found.key}:monitoring"
    assert (event.source_type, event.source_ref) == ("manager_responsibility", found.key)
    assert (event.actor_type, event.actor_ref) == ("manager_agent", "run:round-one")


def test_only_the_detected_child_of_this_round_enters_monitoring_with_a_future_check():
    value = frozen()
    found, case, opened = child(value)
    later = opened + timedelta(minutes=5)
    other, _, _ = child(snapshot(snapshot_id=str(UUID(int=55)), round_plan=None), minutes=3)
    with pytest.raises(InvalidValue, match="only the child this round opened"):
        monitor_round_case(case, other, next_check_at=later, occurred_at=opened, actor_ref="r")
    with pytest.raises(InvalidValue, match="must be in the future"):
        monitor_round_case(case, found, next_check_at=opened, occurred_at=opened, actor_ref="r")
    moved = monitor_round_case(case, found, next_check_at=later, occurred_at=opened, actor_ref="r")
    with pytest.raises(IllegalTransition):
        monitor_round_case(
            moved.case, found, next_check_at=later, occurred_at=opened, actor_ref="r"
        )


def test_the_head_is_the_frozen_plan_copied_onto_the_monitoring_child():
    value = frozen()
    found, case, decision = head(value)
    plan_decision = value.round_plan
    assert isinstance(decision, ManagerResponsibilityRoundDecision)
    assert decision.subject_kind is NextActionSubjectKind.CASE
    assert (decision.subject_id, decision.subject_version) == (case.case_id, case.version)
    assert decision.decision_version == 1 and decision.stop_epoch == 0
    assert decision.round_handoff_ref == found.round_id
    assert decision.producer_handoff_ref is None
    assert decision.supersedes_decision_id == value.initial_decision_id
    assert decision.created_at == case.updated_at
    assert decision.confidence_basis == "reviewed_recurring_plan"
    assert decision.expected_result_ref == f"{found.key}:result"
    assert decision.arguments_ref == f"{found.key}:arguments"
    assert decision.wait_condition_ref is None
    assert decision.decision_id == str(uuid5(UUID(found.round_id), "case-decision"))
    # Every other field is the reviewed plan's own value: policy, pins, tool and arguments hash.
    for name in {f.name for f in fields(plan_decision)} - COPY_FIELDS:
        assert getattr(decision, name) == getattr(plan_decision, name), name
    assert [item.evidence_ref.split(":", 1)[0] for item in decision.basis] == [
        "manager-case",
        "manager-accepted-responsibility",
        "manager-responsibility-round",
    ]


def test_the_head_id_is_fixed_by_the_round_so_a_replay_names_the_same_decision():
    value = frozen()
    _, _, first = head(value)
    _, _, again = head(value)
    assert first.decision_id == again.decision_id
    other = snapshot(
        snapshot_id=str(UUID(int=56)), round_plan=round_plan(), business_date=date(2026, 10, 7)
    )
    assert head(other)[2].decision_id != first.decision_id


def test_a_recheck_plan_keeps_its_reviewed_interval_from_the_round_time():
    """PLAN68 D2: the original created_at -> next_check_at gap, moved to the round."""
    interval = timedelta(hours=2)
    value = frozen(recheck_plan(interval))
    _, case, decision = head(value)
    assert decision.next_check_at == decision.created_at + interval
    assert case.next_check_at == decision.next_check_at
    assert decision.next_check_at > value.round_plan.next_check_at


def test_another_plan_has_no_next_check_and_the_child_is_rechecked_at_the_next_tick():
    value = frozen()
    _, case, decision = head(value)
    assert decision.next_check_at is None
    assert case.next_check_at == decision.created_at + ROUND_FIRST_RECHECK_DELAY


def test_a_wait_plan_waits_on_the_round_condition():
    waiting = round_plan(
        action_kind=NextActionKind.WAIT,
        tool_name=None,
        arguments_ref=None,
        arguments_hash=None,
        wait_condition_ref="intent:wait",
    )
    found, _, decision = head(frozen(waiting))
    assert decision.wait_condition_ref == f"{found.key}:wait"
    assert decision.arguments_ref is None


def test_a_review_accepted_before_0173_has_no_plan_to_copy():
    value = snapshot()
    found, case, opened = child(value)
    with pytest.raises(InvalidValue):
        round_case_next_check_at(value, now=opened)
    with pytest.raises(InvalidValue):
        round_head_decision(
            found, value, case=case, basis=basis(found, case, value, opened), now=opened
        )


def test_the_head_refuses_a_child_that_is_not_this_rounds_monitoring_case():
    value = frozen()
    found, case, opened = monitoring(value)
    detected = child(value)[1]
    with pytest.raises(InvalidValue):
        round_head_decision(
            found, value, case=detected, basis=basis(found, detected, value, opened), now=opened
        )
    other = replace(found, ordinal=found.ordinal + 1)
    with pytest.raises(InvalidValue):
        round_head_decision(
            other, value, case=case, basis=basis(other, case, value, opened), now=opened
        )


@pytest.mark.parametrize(
    "changes",
    [
        {"subject_kind": NextActionSubjectKind.RESPONSIBILITY},
        {"producer_handoff_ref": str(UUID(int=77))},
        {"supersedes_decision_id": None},
        {"stop_epoch": 1},
        {"round_handoff_ref": "not-a-round"},
    ],
)
def test_a_round_decision_is_a_case_copy_of_one_original_plan_and_round(changes):
    _, _, decision = head(frozen())
    values = {f.name: getattr(decision, f.name) for f in fields(decision)}
    with pytest.raises(InvalidValue):
        ManagerResponsibilityRoundDecision(**(values | changes))
