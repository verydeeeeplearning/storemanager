"""직원 연락 야간 보류 규칙(PLAN_70 결정 7): 한국 시간 22:00~08:00에는 발송하지 않는다.

모든 시각은 고정 값이며 시계를 읽지 않는다. 경계는 22:00(보류 시작 포함)과 08:00(보류 끝 제외)이다.
"""

from datetime import UTC, datetime, timedelta

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.korea_time import KST
from src.domain.services.staff_contact_quiet_hours import (
    StaffContactTiming,
    is_staff_contact_quiet,
    staff_contact_release_at,
    staff_contact_sendable_start,
    staff_contact_timing,
)


def kst(hour: int, minute: int = 0, second: int = 0, *, day: int = 10) -> datetime:
    return datetime(2026, 10, day, hour, minute, second, tzinfo=KST)


@pytest.mark.parametrize(
    ("moment", "quiet"),
    [
        (kst(21, 59, 59), False),
        (kst(22, 0, 0), True),
        (kst(23, 30), True),
        (kst(0, 0), True),
        (kst(3, 15), True),
        (kst(7, 59, 59), True),
        (kst(8, 0, 0), False),
        (kst(12, 0), False),
    ],
)
def test_quiet_boundaries_follow_korean_clock_not_utc(moment: datetime, quiet: bool) -> None:
    assert is_staff_contact_quiet(moment) is quiet
    # 같은 순간을 UTC로 표현해도 판정이 같아야 한다. UTC 날짜/시각으로 판정하면 9시간 어긋난다.
    assert is_staff_contact_quiet(moment.astimezone(UTC)) is quiet


def test_naive_moment_is_rejected_instead_of_assumed() -> None:
    with pytest.raises(InvalidValue):
        is_staff_contact_quiet(datetime(2026, 10, 10, 23, 0))


def test_release_is_the_same_instant_outside_quiet_hours() -> None:
    moment = kst(14, 20)
    assert staff_contact_release_at(moment) == moment.astimezone(UTC)


def test_release_after_midnight_is_same_day_eight_and_before_midnight_is_next_day() -> None:
    assert staff_contact_release_at(kst(23, 30)) == kst(8, day=11).astimezone(UTC)
    assert staff_contact_release_at(kst(3, 0, day=11)) == kst(8, day=11).astimezone(UTC)
    assert staff_contact_release_at(kst(22, 0)) == kst(8, day=11).astimezone(UTC)
    assert staff_contact_release_at(kst(7, 59, 59, day=11)) == kst(8, day=11).astimezone(UTC)


def test_sendable_start_is_none_when_the_window_is_entirely_quiet() -> None:
    assert staff_contact_sendable_start(kst(22, 30), kst(7, day=11)) is None
    # 해제 시각 정각에 끝나는 기간에는 보낼 수 있는 순간이 없다(끝은 제외).
    assert staff_contact_sendable_start(kst(22, 30), kst(8, day=11)) is None
    assert staff_contact_sendable_start(kst(22, 30), kst(8, 0, 1, day=11)) == kst(
        8, day=11
    ).astimezone(UTC)


def test_sendable_start_keeps_the_reviewed_start_when_it_is_already_sendable() -> None:
    assert staff_contact_sendable_start(kst(20), kst(23)) == kst(20).astimezone(UTC)


def test_sendable_start_rejects_an_empty_or_reversed_window() -> None:
    with pytest.raises(InvalidValue):
        staff_contact_sendable_start(kst(9), kst(9))
    with pytest.raises(InvalidValue):
        staff_contact_sendable_start(kst(10), kst(9))


@pytest.mark.parametrize(
    ("at", "timing"),
    [
        (kst(19, 59, 59), StaffContactTiming.NOT_YET),
        (kst(20), StaffContactTiming.SEND),
        (kst(21, 59, 59), StaffContactTiming.SEND),
        (kst(22), StaffContactTiming.HOLD),
        (kst(23, 59), StaffContactTiming.HOLD),
        (kst(0, 30, day=11), StaffContactTiming.HOLD),
        (kst(8, day=11), StaffContactTiming.SEND),
        (kst(8, 59, 59, day=11), StaffContactTiming.SEND),
        (kst(9, day=11), StaffContactTiming.EXPIRED),
    ],
)
def test_timing_holds_without_moving_the_reviewed_start_and_expires_at_the_end(
    at: datetime, timing: StaffContactTiming
) -> None:
    reviewed_start, reviewed_end = kst(20), kst(9, day=11)
    assert (
        staff_contact_timing(at, not_before=reviewed_start, execute_before=reviewed_end) is timing
    )


def test_window_that_ends_during_quiet_hours_expires_instead_of_waiting_for_morning() -> None:
    start, end = kst(21), kst(23, 30)
    # 22:30 에는 보류이지만 08:00 이전에 기간이 끝나므로 해제될 일이 없어 만료다.
    assert staff_contact_timing(kst(22, 30), not_before=start, execute_before=end) is (
        StaffContactTiming.EXPIRED
    )
    assert staff_contact_timing(kst(21, 30), not_before=start, execute_before=end) is (
        StaffContactTiming.SEND
    )


def test_hold_never_returns_a_release_before_the_moment() -> None:
    for offset in range(0, 24 * 60, 7):
        moment = kst(0, day=10) + timedelta(minutes=offset)
        release = staff_contact_release_at(moment)
        assert release >= moment.astimezone(UTC)
        assert not is_staff_contact_quiet(release)
