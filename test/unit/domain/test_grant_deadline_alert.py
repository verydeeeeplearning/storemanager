"""PLAN_70 Phase 3 D-03: 지원사업 마감 알림 시점과 하루 1회 점검 시점을 정하는 도메인 규칙.

순수 규칙이라 DB 가 없다. 알림은 마감까지 **정확히** 7일 또는 3일 남은 날에만 나가고,
점검은 한국 시각 오전 9시 이후 하루 한 번만 돈다. 서버는 UTC 로 돌기 때문에 한국 달력과
9시간 어긋나는 구간(UTC 15:00~24:00)이 경계 시험의 핵심이다.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.grant_deadline_alert import (
    DEADLINE_ALERT_DAYS,
    SWEEP_START_HOUR_KST,
    alert_days_left,
    is_sweep_due,
    sweep_date,
)
from src.domain.services.korea_time import KST

_TODAY = date(2026, 6, 24)


def test_the_alert_days_are_seven_and_three() -> None:
    assert DEADLINE_ALERT_DAYS == (7, 3)


@pytest.mark.parametrize(
    ("apply_end", "expected"),
    [
        ("20260701", 7),
        ("2026-07-01", 7),
        ("20260627", 3),
        ("2026-06-27", 3),
    ],
)
def test_an_alert_is_due_with_exactly_seven_or_three_days_left(
    apply_end: str, expected: int
) -> None:
    assert alert_days_left(apply_end, today=_TODAY) == expected


@pytest.mark.parametrize(
    "apply_end",
    [
        "20260625",  # 1일 남음
        "20260626",  # 2일 남음
        "20260628",  # 4일 남음
        "20260629",  # 5일 남음
        "20260630",  # 6일 남음
        "20260702",  # 8일 남음
        "20260624",  # 오늘 마감(0일)
        "20260623",  # 어제 마감
        "20260101",  # 오래전 마감
        "20261224",  # 한참 남음
        None,
        "",
        "마감 미정",
    ],
)
def test_no_alert_on_any_other_day_or_when_the_deadline_is_unknown(apply_end: str | None) -> None:
    assert alert_days_left(apply_end, today=_TODAY) is None


def test_a_month_boundary_does_not_shift_the_count() -> None:
    assert alert_days_left("20260705", today=date(2026, 6, 28)) == 7


def test_a_leap_day_is_counted() -> None:
    # 2028 은 윤년이다: 2월 24일에서 3월 2일까지 7일. 2027 은 평년이라 2월 23일에서 3월 2일까지 7일.
    assert alert_days_left("20280302", today=date(2028, 2, 24)) == 7
    assert alert_days_left("20270302", today=date(2027, 2, 23)) == 7


def test_the_sweep_starts_at_the_korean_morning_hour() -> None:
    assert SWEEP_START_HOUR_KST == 9
    assert is_sweep_due(datetime(2026, 6, 24, 8, 59, tzinfo=KST)) is False
    assert is_sweep_due(datetime(2026, 6, 24, 9, 0, tzinfo=KST)) is True
    assert is_sweep_due(datetime(2026, 6, 24, 23, 59, tzinfo=KST)) is True
    assert is_sweep_due(datetime(2026, 6, 24, 0, 0, tzinfo=KST)) is False


def test_the_sweep_reads_the_korean_clock_not_the_utc_clock() -> None:
    # UTC 6월 24일 23:30 은 한국 6월 25일 08:30 이다. UTC 시각으로 보면 점검 시각을 넘긴 것처럼
    # 보이지만 한국은 아직 아침 9시 전이다.
    before = datetime(2026, 6, 24, 23, 30, tzinfo=UTC)
    assert is_sweep_due(before) is False
    assert sweep_date(before) == date(2026, 6, 25)
    # UTC 6월 25일 00:00 은 한국 6월 25일 09:00 이다.
    at_start = datetime(2026, 6, 25, 0, 0, tzinfo=UTC)
    assert is_sweep_due(at_start) is True
    assert sweep_date(at_start) == date(2026, 6, 25)


def test_a_clock_without_a_timezone_is_refused() -> None:
    naive = datetime(2026, 6, 24, 12, 0)
    with pytest.raises(InvalidValue):
        is_sweep_due(naive)
    with pytest.raises(InvalidValue):
        sweep_date(naive)
