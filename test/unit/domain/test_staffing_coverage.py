"""필요 인원 대비 부족 구간을 서버가 계산한다 (P71-F018).

점주가 정한 시간대별 필요 인원과 초안의 배정 구간만으로 부족 구간을 계산한다. 클라이언트가 보낸
부족 목록이 비어 있어도 이 계산 결과는 숨겨지지 않아야 한다.
"""

from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.staffing_coverage import (
    DemandSlot,
    Shortfall,
    find_shortfalls,
    validate_demand,
)

KST = timezone(timedelta(hours=9))
MONDAY = date(2026, 7, 13)


def at(day_offset: int, hour: int, minute: int = 0) -> datetime:
    base = datetime(2026, 7, 13, tzinfo=KST) + timedelta(days=day_offset)
    return base.replace(hour=hour, minute=minute)


def monday_lunch(required: int = 2) -> DemandSlot:
    return DemandSlot(weekday=1, start_minute=11 * 60, end_minute=14 * 60, required=required)


def test_a_fully_covered_slot_has_no_shortfall() -> None:
    spans = [(at(0, 10), at(0, 15)), (at(0, 11), at(0, 14))]
    assert find_shortfalls([monday_lunch()], spans, week_start=MONDAY, tz=KST) == []


def test_no_assignment_leaves_the_whole_required_headcount_uncovered() -> None:
    assert find_shortfalls([monday_lunch()], [], week_start=MONDAY, tz=KST) == [
        Shortfall(start_at=at(0, 11), end_at=at(0, 14), shortfall=2)
    ]


def test_one_person_for_two_required_leaves_one_missing_for_the_whole_slot() -> None:
    spans = [(at(0, 9), at(0, 18))]
    assert find_shortfalls([monday_lunch()], spans, week_start=MONDAY, tz=KST) == [
        Shortfall(start_at=at(0, 11), end_at=at(0, 14), shortfall=1)
    ]


def test_partial_cover_splits_the_slot_into_the_missing_parts() -> None:
    spans = [(at(0, 11), at(0, 13)), (at(0, 12), at(0, 14))]
    # 11-12 has one person, 12-13 has two, 13-14 has one.
    assert find_shortfalls([monday_lunch()], spans, week_start=MONDAY, tz=KST) == [
        Shortfall(start_at=at(0, 11), end_at=at(0, 12), shortfall=1),
        Shortfall(start_at=at(0, 13), end_at=at(0, 14), shortfall=1),
    ]


def test_adjacent_segments_with_the_same_shortfall_are_merged() -> None:
    spans = [(at(0, 11), at(0, 12)), (at(0, 12), at(0, 13)), (at(0, 13), at(0, 14))]
    # One person at all times, two required: one continuous shortfall of 1.
    assert find_shortfalls([monday_lunch()], spans, week_start=MONDAY, tz=KST) == [
        Shortfall(start_at=at(0, 11), end_at=at(0, 14), shortfall=1)
    ]


def test_neighbouring_segments_with_different_shortfalls_stay_separate() -> None:
    # Three required: 11-12 has none, 12-13 has one, 13-14 has none.
    spans = [(at(0, 12), at(0, 13))]
    assert find_shortfalls([monday_lunch(required=3)], spans, week_start=MONDAY, tz=KST) == [
        Shortfall(start_at=at(0, 11), end_at=at(0, 12), shortfall=3),
        Shortfall(start_at=at(0, 12), end_at=at(0, 13), shortfall=2),
        Shortfall(start_at=at(0, 13), end_at=at(0, 14), shortfall=3),
    ]


def test_the_assignment_must_overlap_the_slot_day_not_just_the_hours() -> None:
    # Tuesday 11-14 does not cover Monday's lunch.
    spans = [(at(1, 11), at(1, 14)), (at(1, 11), at(1, 14))]
    assert find_shortfalls([monday_lunch()], spans, week_start=MONDAY, tz=KST) == [
        Shortfall(start_at=at(0, 11), end_at=at(0, 14), shortfall=2)
    ]


def test_an_assignment_across_midnight_covers_both_days() -> None:
    late = DemandSlot(weekday=2, start_minute=0, end_minute=120, required=1)
    spans = [(at(0, 22), at(1, 3))]
    assert find_shortfalls([late], spans, week_start=MONDAY, tz=KST) == []


def test_each_weekday_slot_is_judged_on_its_own_date() -> None:
    both = [
        DemandSlot(weekday=1, start_minute=600, end_minute=660, required=1),
        DemandSlot(weekday=3, start_minute=600, end_minute=660, required=1),
    ]
    spans = [(at(0, 10), at(0, 11))]
    assert find_shortfalls(both, spans, week_start=MONDAY, tz=KST) == [
        Shortfall(start_at=at(2, 10), end_at=at(2, 11), shortfall=1)
    ]


def test_instants_are_compared_in_absolute_time_not_by_offset() -> None:
    spans = [(at(0, 11).astimezone(UTC), at(0, 14).astimezone(UTC))] * 2
    assert find_shortfalls([monday_lunch()], spans, week_start=MONDAY, tz=KST) == []


class TestValidateDemand:
    def test_accepts_non_overlapping_slots(self) -> None:
        validate_demand(
            [
                DemandSlot(1, 600, 660, 2),
                DemandSlot(1, 660, 720, 3),
                DemandSlot(2, 600, 660, 1),
            ]
        )

    @pytest.mark.parametrize(
        "slot",
        [
            DemandSlot(0, 600, 660, 1),
            DemandSlot(8, 600, 660, 1),
            DemandSlot(1, 660, 660, 1),
            DemandSlot(1, 700, 660, 1),
            DemandSlot(1, -1, 60, 1),
            DemandSlot(1, 600, 1441, 1),
            DemandSlot(1, 600, 660, 0),
            DemandSlot(1, 600, 660, 101),
        ],
    )
    def test_rejects_out_of_range_slots(self, slot: DemandSlot) -> None:
        with pytest.raises(InvalidValue):
            validate_demand([slot])

    def test_rejects_overlapping_slots_on_the_same_weekday(self) -> None:
        with pytest.raises(InvalidValue):
            validate_demand([DemandSlot(1, 600, 700, 1), DemandSlot(1, 660, 720, 1)])

    def test_rejects_an_empty_demand(self) -> None:
        with pytest.raises(InvalidValue):
            validate_demand([])
