"""PLAN68 finite responsibility rounds: the due reviewed slot and the child it opens.

A round never writes the parent. Its durable key binds the accepted review, the parent's stop
epoch and the slot ordinal, and every round re-checks the same reviewed scope (fixed scope,
user decision 2026-10-07).
"""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from uuid import UUID

import pytest
from src.domain.entities.manager_responsibility import (
    ManagerResponsibility,
    ManagerWorkScope,
    ResponsibilityState,
    transition_manager_responsibility,
)
from src.domain.errors import CrossTenantAccess, InvalidValue
from src.domain.services.manager_responsibility_round import (
    open_round_case,
    plan_responsibility_round,
    round_business_date,
)
from src.domain.value_objects.manager import CaseLifecycle

from test.unit.domain.test_manager_recurring_acceptance_contracts import snapshot
from test.unit.domain.test_manager_recurring_review import recurring_payload, schedule
from test.unit.domain.test_responsibility_contracts import POLICY

DAY = timedelta(days=1)


def parent(value, **changes) -> ManagerResponsibility:
    terms = value.reviewed_payload.schedule
    fields = dict(
        responsibility_id=value.responsibility_id,
        scope=value.scope,
        objective_ref="private-conversation:one",
        success_contract_ref="completion:menu-cost",
        observation_scope_ref="manager-observation:store:F05",
        policy=POLICY,
        recurring=True,
        state=ResponsibilityState.ACTIVE,
        version=1,
        stop_epoch=0,
        starts_at=terms.starts_at,
        ends_at=terms.ends_at,
        created_at=value.accepted_at,
        updated_at=terms.starts_at,
        acceptance_ref=f"accepted-responsibility:{value.snapshot_id}",
        wakeup_ref="wakeup:first",
    )
    return ManagerResponsibility(**(fields | changes))


def plan(value=None, owner=None, *, at):
    value = value or snapshot()
    return plan_responsibility_round(snapshot=value, responsibility=owner or parent(value), now=at)


def test_the_first_due_slot_opens_ordinal_zero_and_reserves_the_next_reviewed_slot():
    value = snapshot()
    start = value.reviewed_payload.schedule.starts_at
    found = plan(value, at=start + timedelta(minutes=1))
    assert (found.ordinal, found.slot_at, found.next_due_at) == (0, start, start + DAY)
    assert found.stop_epoch == 0
    assert found.tenant_id == value.scope.tenant_id
    assert found.responsibility_id == value.responsibility_id
    assert found.snapshot_id == value.snapshot_id
    assert found.goal_ref == f"accepted-responsibility:{value.snapshot_id}"


def test_the_next_parent_wakeup_id_is_fixed_by_the_round_and_absent_after_the_last_slot():
    start = snapshot().reviewed_payload.schedule.starts_at
    first = plan(at=start + timedelta(minutes=1))
    assert plan(at=start + timedelta(hours=23)).next_commitment_id == first.next_commitment_id
    UUID(first.next_commitment_id)
    second = plan(at=start + DAY)
    assert second.next_commitment_id not in {first.next_commitment_id, None}
    assert first.next_commitment_id not in {first.round_id, first.case_id}
    assert plan(at=start + 6 * DAY).next_commitment_id is None


def test_missed_slots_merge_into_the_latest_reviewed_slot():
    start = snapshot().reviewed_payload.schedule.starts_at
    found = plan(at=start + 3 * DAY + timedelta(hours=5))
    assert (found.ordinal, found.slot_at, found.next_due_at) == (
        3,
        start + 3 * DAY,
        start + 4 * DAY,
    )


def test_the_last_slot_has_no_next_round_because_the_window_closes():
    start = snapshot().reviewed_payload.schedule.starts_at
    found = plan(at=start + 6 * DAY + timedelta(hours=1))
    assert (found.ordinal, found.next_due_at) == (6, None)
    assert found.next_source_ref is None


def test_no_round_opens_outside_the_reviewed_window():
    terms = snapshot().reviewed_payload.schedule
    assert plan(at=terms.starts_at - timedelta(microseconds=1)) is None
    assert plan(at=terms.ends_at) is None


def test_a_scheduled_parent_opens_its_first_round_only_from_the_reviewed_start():
    value = snapshot()
    start = value.reviewed_payload.schedule.starts_at
    reserved = parent(value, state=ResponsibilityState.SCHEDULED, updated_at=value.accepted_at)
    assert plan(value, reserved, at=start - timedelta(seconds=1)) is None
    assert plan(value, reserved, at=start).ordinal == 0


def test_a_stopped_parent_never_opens_a_round():
    value = snapshot()
    start = value.reviewed_payload.schedule.starts_at
    stopped = transition_manager_responsibility(
        responsibility=parent(value),
        scope=value.scope,
        expected_version=1,
        expected_stop_epoch=0,
        target=ResponsibilityState.STOP_REQUESTED,
        at=start + timedelta(hours=1),
    )
    assert plan(value, stopped, at=start + timedelta(hours=2)) is None


def test_the_round_key_binds_the_review_the_stop_epoch_and_the_slot():
    start = snapshot().reviewed_payload.schedule.starts_at
    first = plan(at=start + timedelta(minutes=1))
    assert plan(at=start + timedelta(hours=23)) == first
    second = plan(at=start + DAY)
    later_epoch = replace(first, stop_epoch=1)
    other_tenant = replace(first, tenant_id=str(UUID(int=99)))
    keys = {first.key, second.key, later_epoch.key}
    assert len(keys) == 3
    assert len({first.round_id, second.round_id, later_epoch.round_id, other_tenant.round_id}) == 4
    assert len({first.case_id, second.case_id, later_epoch.case_id, other_tenant.case_id}) == 4
    assert first.goal_ref == second.goal_ref == later_epoch.goal_ref
    assert first.next_source_ref != second.next_source_ref
    assert first.next_source_ref.startswith(first.goal_ref)


@pytest.mark.parametrize(
    "changes",
    [
        {"responsibility_id": str(UUID(int=77))},
        {"acceptance_ref": "accepted-responsibility:" + str(UUID(int=78))},
    ],
)
def test_a_round_refuses_a_parent_that_is_not_the_reviewed_one(changes):
    value = snapshot()
    start = value.reviewed_payload.schedule.starts_at
    with pytest.raises(InvalidValue):
        plan(value, parent(value, **changes), at=start + timedelta(minutes=1))


def test_the_round_refuses_a_naive_clock():
    start = snapshot().reviewed_payload.schedule.starts_at
    with pytest.raises(InvalidValue):
        plan(at=start.replace(tzinfo=None))


def test_the_child_case_is_an_open_detected_task_bound_to_the_round():
    value = snapshot()
    start = value.reviewed_payload.schedule.starts_at
    found = plan(value, at=start + timedelta(minutes=1))
    opened = start + timedelta(minutes=2)
    change = open_round_case(found, value, opened_at=opened, actor_ref="run:round-one")
    case = change.case
    assert case.case_id == found.case_id
    assert (case.tenant_id, case.store_id) == (value.scope.tenant_id, value.scope.store_id)
    assert case.source_type == "manager_responsibility"
    assert case.source_ref == found.key
    assert case.source_fingerprint == sha256(found.key.encode()).hexdigest()
    assert case.goal_ref == found.goal_ref
    assert case.feature_id == value.reviewed_payload.feature_id
    assert case.primary_capability_id == value.reviewed_payload.capability_ref
    assert case.lifecycle is CaseLifecycle.DETECTED and case.version == 1
    assert case.next_check_at is None and case.due_at is None
    assert case.freshness.stale_after == value.expires_at
    assert found.goal_ref in case.canonical_refs
    assert set(case.evidence_refs) == {found.goal_ref, found.key}
    assert change.event.event_type == "case.opened"
    assert change.event.idempotency_key == found.key
    assert (change.event.actor_type, change.event.actor_ref) == ("manager_agent", "run:round-one")


def test_the_child_case_refuses_a_round_of_another_review():
    value = snapshot()
    start = value.reviewed_payload.schedule.starts_at
    found = plan(value, at=start + timedelta(minutes=1))
    other = snapshot(snapshot_id=str(UUID(int=55)))
    with pytest.raises(InvalidValue):
        open_round_case(found, other, opened_at=start + timedelta(minutes=2), actor_ref="run:x")


def test_an_accepted_parent_stop_is_the_v2_epoch1_barrier_without_a_wakeup():
    """Sentinel for C6: the stop shape the 0174 fence will admit for an accepted parent."""
    value = snapshot()
    active = parent(value)
    stopped = transition_manager_responsibility(
        responsibility=active,
        scope=value.scope,
        expected_version=1,
        expected_stop_epoch=0,
        target=ResponsibilityState.STOP_REQUESTED,
        at=value.reviewed_payload.schedule.starts_at + timedelta(hours=1),
    )
    assert (stopped.state, stopped.version, stopped.stop_epoch) == (
        ResponsibilityState.STOP_REQUESTED,
        2,
        1,
    )
    assert stopped.wakeup_ref is None
    assert stopped.acceptance_ref == active.acceptance_ref


@pytest.mark.parametrize("target", [ResponsibilityState.PAUSED, ResponsibilityState.STOPPED])
def test_a_paused_or_stopped_parent_never_opens_a_round(target):
    value = snapshot()
    start = value.reviewed_payload.schedule.starts_at
    current = parent(value)
    path = [ResponsibilityState.PAUSED]
    if target is ResponsibilityState.STOPPED:
        path = [ResponsibilityState.STOP_REQUESTED, ResponsibilityState.STOPPED]
    for step, state in enumerate(path, start=1):
        current = transition_manager_responsibility(
            responsibility=current,
            scope=value.scope,
            expected_version=current.version,
            expected_stop_epoch=current.stop_epoch,
            target=state,
            at=start + timedelta(hours=step),
            control_ref=None if state is ResponsibilityState.STOP_REQUESTED else "control:one",
        )
    assert current.state is target
    assert plan(value, current, at=start + timedelta(hours=5)) is None


def test_a_parent_of_another_tenant_is_refused():
    value = snapshot()
    start = value.reviewed_payload.schedule.starts_at
    foreign = parent(value, scope=ManagerWorkScope(str(UUID(int=91)), value.scope.store_id))
    with pytest.raises(CrossTenantAccess):
        plan(value, foreign, at=start + timedelta(minutes=1))


def test_a_cadence_that_does_not_divide_the_window_keeps_only_slots_inside_it():
    reviewed = replace(recurring_payload(), schedule=schedule(recurrence_seconds=2 * 86400))
    value = snapshot(reviewed_payload=reviewed)
    start = reviewed.schedule.starts_at
    middle = plan(value, at=start + 4 * DAY + timedelta(hours=1))
    assert (middle.ordinal, middle.next_due_at) == (2, start + 6 * DAY)
    last = plan(value, at=start + 6 * DAY + timedelta(hours=1))
    assert (last.ordinal, last.slot_at, last.next_due_at) == (3, start + 6 * DAY, None)


@pytest.mark.parametrize(
    "changes",
    [
        {"tenant_id": "x"},
        {"responsibility_id": "not-a-uuid"},
        {"snapshot_id": ""},
        {"stop_epoch": -1},
        {"stop_epoch": True},
        {"ordinal": -1},
        {"slot_at": "now"},
        {"next_due_at": "later"},
    ],
)
def test_a_round_value_refuses_an_invalid_identity_or_clock(changes):
    start = snapshot().reviewed_payload.schedule.starts_at
    found = plan(at=start + timedelta(minutes=1))
    with pytest.raises(InvalidValue):
        replace(found, **changes)
    with pytest.raises(InvalidValue):
        replace(found, slot_at=found.slot_at.replace(tzinfo=None))
    with pytest.raises(InvalidValue):
        replace(found, next_due_at=found.slot_at)


@pytest.mark.parametrize("opened", [-timedelta(seconds=1), None])
def test_the_child_case_opens_only_inside_its_round(opened):
    value = snapshot()
    start = value.reviewed_payload.schedule.starts_at
    found = plan(value, at=start + timedelta(minutes=1))
    at = value.expires_at if opened is None else found.slot_at + opened
    with pytest.raises(InvalidValue):
        open_round_case(found, value, opened_at=at, actor_ref="run:round-one")


def test_two_rounds_open_two_distinct_children_of_the_same_goal():
    value = snapshot()
    start = value.reviewed_payload.schedule.starts_at
    children = [
        open_round_case(
            plan(value, at=start + offset), value, opened_at=start + offset, actor_ref="run:x"
        ).case
        for offset in (timedelta(minutes=1), DAY + timedelta(minutes=1))
    ]
    first, second = children
    assert first.goal_ref == second.goal_ref
    assert first.case_id != second.case_id
    assert first.source_ref != second.source_ref
    assert first.source_fingerprint != second.source_fingerprint


def test_a_round_works_on_its_slot_s_korean_business_day():
    """PLAN68 rounds D5 (user decision 2026-10-07): each child checks its own round's day."""
    assert round_business_date(datetime(2026, 10, 7, 14, 59, tzinfo=UTC)) == date(2026, 10, 7)
    assert round_business_date(datetime(2026, 10, 7, 15, 0, tzinfo=UTC)) == date(2026, 10, 8)
    with pytest.raises(InvalidValue):
        round_business_date(datetime(2026, 10, 7, 15, 0))
