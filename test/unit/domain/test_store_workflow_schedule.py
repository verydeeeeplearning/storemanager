"""Calendar slots retain local weekday/date through delay and DST transitions."""

from datetime import UTC, datetime

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.store_workflow_schedule import due_schedule, next_schedule_at


def trigger(**changes):
    return {"kind": "daily", "time": "09:00", "timezone": "Asia/Seoul", **changes}


def at(value):
    return datetime.fromisoformat(value).astimezone(UTC)


def test_next_slot_is_strictly_future_and_friday_only_overrides_enabled_day():
    schedule = trigger(weekdays=[0, 4], friday_time="18:00")
    assert next_schedule_at(schedule, after=at("2026-10-23T18:00:00+09:00")) == at(
        "2026-10-26T09:00:00+09:00"
    )
    assert next_schedule_at(schedule, after=at("2026-10-23T09:00:00+09:00")) == at(
        "2026-10-23T18:00:00+09:00"
    )
    assert next_schedule_at(
        trigger(weekdays=[0], friday_time="18:00"), after=at("2026-10-23T09:00:00+09:00")
    ) == at("2026-10-26T09:00:00+09:00")


def test_restart_coalesces_latest_slot_and_uses_slot_local_business_date():
    occurrence = due_schedule(
        trigger(),
        next_due_at=at("2026-10-01T09:00:00+09:00"),
        now=at("2026-10-25T09:01:00+09:00"),
    )
    assert occurrence.scheduled_for_at == at("2026-10-25T09:00:00+09:00")
    assert occurrence.business_date.isoformat() == "2026-10-24"
    assert occurrence.coalesced_from_at == at("2026-10-01T09:00:00+09:00")
    assert occurrence.next_due_at == at("2026-10-26T09:00:00+09:00")
    assert (
        due_schedule(
            trigger(), next_due_at=occurrence.next_due_at, now=at("2026-10-25T09:01:00+09:00")
        )
        is None
    )


def test_dst_gap_weekly_slot_skips_to_two_weeks_after_previous_slot():
    schedule = trigger(time="02:30", timezone="America/New_York", weekdays=[6])
    assert next_schedule_at(schedule, after=at("2026-03-01T02:30:00-05:00")) == at(
        "2026-03-15T02:30:00-04:00"
    )


def test_dst_fold_runs_first_fold_once_and_never_second_fold():
    schedule = trigger(time="01:30", timezone="America/New_York")
    first = at("2026-11-01T01:30:00-04:00")
    assert next_schedule_at(schedule, after=at("2026-11-01T01:29:00-04:00")) == first
    assert next_schedule_at(schedule, after=first) == at("2026-11-02T01:30:00-05:00")
    occurrence = due_schedule(schedule, next_due_at=first, now=at("2026-11-01T01:45:00-05:00"))
    assert occurrence.scheduled_for_at == first
    assert occurrence.coalesced_from_at is None


def test_local_date_can_differ_from_seoul_and_invalid_clocks_fail():
    occurrence = due_schedule(
        trigger(time="23:30", timezone="America/Los_Angeles"),
        next_due_at=at("2026-10-23T23:30:00-07:00"),
        now=at("2026-10-24T06:31:00+00:00"),
    )
    assert occurrence.business_date.isoformat() == "2026-10-22"
    with pytest.raises(InvalidValue):
        next_schedule_at(trigger(), after=datetime(2026, 10, 25))
    with pytest.raises(InvalidValue):
        next_schedule_at({"kind": "manual"}, after=at("2026-10-25T00:00:00Z"))
