"""PLAN_70 Phase 7.1: native responsibility rounds.

Round key, latest-only merge of missed slots (P6), no round for a stopped responsibility (P7),
the Korean business date of a slot (D5) and the stop/resume transitions.
"""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from src.domain.entities.manager_native_responsibility import (
    NATIVE_FIRST_WAKE_DELAY,
    NativeResponsibility,
    NativeResponsibilityState,
    first_wakeup_due_at,
    plan_native_round,
    resume_native_responsibility,
    stop_native_responsibility,
)
from src.domain.entities.manager_recurring_intent import (
    ManagerResponsibilitySchedule,
    ResponsibilityRestartMode,
)
from src.domain.errors import IllegalTransition, InvalidValue, ManagerContractConflict

START = datetime(2026, 3, 1, 0, 0, tzinfo=UTC)
HOUR = timedelta(hours=1)


def schedule(**changes) -> ManagerResponsibilitySchedule:
    values = dict(
        starts_at=START,
        ends_at=START + timedelta(days=3),
        recurrence_seconds=3600,
        restart_mode=ResponsibilityRestartMode.LATEST_ONLY,
    )
    return ManagerResponsibilitySchedule(**(values | changes))


def parent(**changes) -> NativeResponsibility:
    values = dict(
        tenant_id=str(uuid4()),
        snapshot_id=str(uuid4()),
        origin_case_id=str(uuid4()),
        store_id=str(uuid4()),
        accepted_by=str(uuid4()),
        acting_for_role="owner",
        feature_id="F05",
        schedule=schedule(),
        expires_at=START + timedelta(days=14),
        created_at=START - timedelta(minutes=5),
    )
    return NativeResponsibility(**(values | changes))


def test_a_new_parent_is_active_at_version_one_with_a_stable_identity():
    value = parent()
    assert value.state is NativeResponsibilityState.ACTIVE
    assert (value.version, value.stop_epoch) == (1, 0)
    same = replace(value)
    assert value.responsibility_id == same.responsibility_id
    UUID(value.responsibility_id)
    assert parent().responsibility_id != value.responsibility_id


def test_round_key_binds_the_review_the_stop_epoch_and_the_slot_ordinal():
    value = parent()
    found = plan_native_round(value, now=START + 2 * HOUR + timedelta(minutes=3))
    assert found is not None
    assert found.key == (f"native-responsibility-round:{value.snapshot_id}:e0:r2")
    assert found.round_id != found.case_id
    UUID(found.round_id)
    UUID(found.case_id)
    again = plan_native_round(value, now=START + 2 * HOUR + timedelta(minutes=50))
    assert again == found, "a replay inside the same slot converges on the same round"
    stopped_then_reopened = replace(value, stop_epoch=1)
    other = plan_native_round(stopped_then_reopened, now=START + 2 * HOUR)
    assert other is not None and other.key != found.key and other.round_id != found.round_id


def test_missed_slots_merge_into_the_latest_reviewed_slot_only():
    value = parent()
    found = plan_native_round(value, now=START + 5 * HOUR + timedelta(minutes=30))
    assert found is not None
    assert (found.ordinal, found.slot_at) == (5, START + 5 * HOUR)
    assert found.next_due_at == START + 6 * HOUR


def test_no_round_before_the_window_or_after_it_ends():
    value = parent()
    assert plan_native_round(value, now=START - timedelta(seconds=1)) is None
    assert plan_native_round(value, now=value.schedule.ends_at) is None
    assert plan_native_round(value, now=value.schedule.ends_at + HOUR) is None


def test_the_last_slot_has_no_following_wakeup():
    value = parent(schedule=schedule(ends_at=START + 3 * HOUR))
    found = plan_native_round(value, now=START + 2 * HOUR + timedelta(minutes=10))
    assert found is not None and found.ordinal == 2
    assert found.next_due_at is None
    assert found.next_commitment_id is None
    assert found.next_source_ref is None


def test_following_wakeup_identity_is_fixed_by_the_round():
    value = parent()
    found = plan_native_round(value, now=START + HOUR)
    assert found is not None
    UUID(found.next_commitment_id)
    assert found.next_source_ref == f"native-responsibility-round:{value.snapshot_id}:e0:r2"
    assert (
        plan_native_round(value, now=START + HOUR + timedelta(minutes=1)).next_commitment_id
        == found.next_commitment_id
    )


def test_a_stopped_responsibility_has_no_round_at_any_time():
    value = parent()
    stopped = stop_native_responsibility(
        value, expected_version=1, expected_stop_epoch=0, now=START + HOUR
    )
    assert plan_native_round(stopped, now=START + 2 * HOUR) is None
    assert plan_native_round(stopped, now=START + 200 * HOUR) is None


@pytest.mark.parametrize(
    ("slot", "expected"),
    [
        (datetime(2026, 3, 1, 14, 59, 59, tzinfo=UTC), date(2026, 3, 1)),
        (datetime(2026, 3, 1, 15, 0, 0, tzinfo=UTC), date(2026, 3, 2)),
        (datetime(2026, 3, 1, 23, 0, 0, tzinfo=UTC), date(2026, 3, 2)),
    ],
)
def test_the_business_date_is_the_korean_date_of_the_slot(slot, expected):
    value = parent(schedule=schedule(starts_at=slot, ends_at=slot + timedelta(days=2)))
    found = plan_native_round(value, now=slot + timedelta(minutes=1))
    assert found is not None and found.slot_at == slot
    assert found.business_date == expected


def test_each_round_works_on_its_own_korean_day_not_the_reviewed_day():
    first_day = datetime(2026, 3, 1, 0, 0, tzinfo=UTC)
    value = parent(
        schedule=schedule(
            starts_at=first_day, ends_at=first_day + timedelta(days=5), recurrence_seconds=86400
        )
    )
    third = plan_native_round(value, now=first_day + timedelta(days=2, hours=1))
    assert third is not None and third.ordinal == 2
    assert third.business_date == date(2026, 3, 3)


def test_first_wakeup_waits_for_the_window_or_the_next_tick():
    value = parent()
    after_start = START + timedelta(hours=2)
    assert (
        first_wakeup_due_at(value.schedule, now=after_start)
        == after_start + NATIVE_FIRST_WAKE_DELAY
    )
    before = START - timedelta(hours=3)
    assert first_wakeup_due_at(value.schedule, now=before) == START


def test_stop_is_a_version_and_epoch_cas():
    value = parent()
    stopped = stop_native_responsibility(
        value, expected_version=1, expected_stop_epoch=0, now=START + HOUR
    )
    assert stopped.state is NativeResponsibilityState.STOPPED
    assert (stopped.version, stopped.stop_epoch) == (2, 1)
    assert stopped.stopped_at == START + HOUR
    with pytest.raises(ManagerContractConflict):
        stop_native_responsibility(value, expected_version=2, expected_stop_epoch=0, now=START)
    with pytest.raises(ManagerContractConflict):
        stop_native_responsibility(value, expected_version=1, expected_stop_epoch=1, now=START)
    with pytest.raises(ManagerContractConflict):
        stop_native_responsibility(
            stopped, expected_version=2, expected_stop_epoch=1, now=START + 2 * HOUR
        )


def test_resume_is_always_refused_and_a_new_review_is_required():
    value = parent()
    with pytest.raises(IllegalTransition):
        resume_native_responsibility(value)
    stopped = stop_native_responsibility(
        value, expected_version=1, expected_stop_epoch=0, now=START + HOUR
    )
    with pytest.raises(IllegalTransition):
        resume_native_responsibility(stopped)


def test_an_open_parent_reports_whether_its_window_has_ended():
    value = parent()
    assert value.is_open(START + HOUR)
    assert not value.is_open(value.schedule.ends_at)
    stopped = stop_native_responsibility(
        value, expected_version=1, expected_stop_epoch=0, now=START + HOUR
    )
    assert not stopped.is_open(START + 2 * HOUR)


def test_invalid_parent_values_are_refused():
    with pytest.raises(InvalidValue):
        parent(acting_for_role="staff")
    with pytest.raises(InvalidValue):
        parent(tenant_id="not-a-uuid")
    with pytest.raises(InvalidValue):
        parent(expires_at=START + timedelta(days=1))  # retention must cover the whole window
    with pytest.raises(InvalidValue):
        parent(version=0)
