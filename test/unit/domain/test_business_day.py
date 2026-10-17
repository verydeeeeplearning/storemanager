"""P71-F024: 서울 영업일 경계 규칙.

영업일은 점주가 정한 마감 시각(서울 시각, 0~11시)에 시작한다. 마감 시각 0시는 서울 달력일이고,
야간 영업 매장은 5시 같은 값을 쓴다. 이 규칙이 틀리면 자정 이후 거래와 익일 취소가 엉뚱한 날의
정산에 들어가므로 경계 시각을 초 단위로 고정한다. 모든 입력은 시간대가 있는 시각이다.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.business_day import (
    CALENDAR_DAY,
    BusinessDayRule,
    assign_cancellation,
    business_date_of,
    business_day_window,
    business_period,
)
from src.domain.services.korea_time import KST

NIGHT = BusinessDayRule(cutoff_hour=5)


def kst(year: int, month: int, day: int, hour: int = 0, minute: int = 0, second: int = 0):
    return datetime(year, month, day, hour, minute, second, tzinfo=KST)


class TestRule:
    def test_default_rule_is_the_seoul_calendar_day(self) -> None:
        assert CALENDAR_DAY.cutoff_hour == 0

    @pytest.mark.parametrize("bad", [-1, 12, 24, True, "5", 5.0, None])
    def test_cutoff_hour_must_be_an_integer_from_0_to_11(self, bad) -> None:
        with pytest.raises(InvalidValue):
            BusinessDayRule(cutoff_hour=bad)  # type: ignore[arg-type]


class TestBusinessDateOf:
    def test_calendar_rule_switches_exactly_at_seoul_midnight(self) -> None:
        assert business_date_of(kst(2026, 10, 1, 23, 59, 59)) == date(2026, 10, 1)
        assert business_date_of(kst(2026, 10, 2, 0, 0, 0)) == date(2026, 10, 2)

    def test_the_utc_date_does_not_decide_the_business_day(self) -> None:
        # 2026-10-01 15:00 UTC 는 서울 10-02 00:00 이다. UTC 날짜(10-01)로 읽으면 하루 늦다.
        moment = datetime(2026, 10, 1, 15, 0, tzinfo=UTC)
        assert business_date_of(moment) == date(2026, 10, 2)
        assert business_date_of(datetime(2026, 10, 1, 14, 59, 59, tzinfo=UTC)) == date(2026, 10, 1)

    def test_after_midnight_sales_belong_to_the_previous_day_under_a_night_rule(self) -> None:
        assert business_date_of(kst(2026, 10, 2, 0, 0, 0), NIGHT) == date(2026, 10, 1)
        assert business_date_of(kst(2026, 10, 2, 1, 30), NIGHT) == date(2026, 10, 1)
        assert business_date_of(kst(2026, 10, 2, 4, 59, 59), NIGHT) == date(2026, 10, 1)

    def test_the_night_rule_switches_exactly_at_the_cutoff_hour(self) -> None:
        assert business_date_of(kst(2026, 10, 2, 5, 0, 0), NIGHT) == date(2026, 10, 2)
        assert business_date_of(kst(2026, 10, 2, 23, 59, 59), NIGHT) == date(2026, 10, 2)

    def test_month_and_year_boundaries_roll_back_correctly(self) -> None:
        assert business_date_of(kst(2026, 11, 1, 2, 0), NIGHT) == date(2026, 10, 31)
        assert business_date_of(kst(2027, 1, 1, 3, 0), NIGHT) == date(2026, 12, 31)

    def test_a_moment_without_a_timezone_is_rejected(self) -> None:
        with pytest.raises(InvalidValue):
            business_date_of(datetime(2026, 10, 1, 12, 0))


class TestBusinessDayWindow:
    def test_window_starts_at_the_cutoff_hour_and_lasts_24_hours(self) -> None:
        start, end = business_day_window(date(2026, 10, 1), NIGHT)
        assert start == kst(2026, 10, 1, 5)
        assert end == kst(2026, 10, 2, 5)

    def test_calendar_window_is_midnight_to_midnight(self) -> None:
        start, end = business_day_window(date(2026, 10, 1), CALENDAR_DAY)
        assert (start, end) == (kst(2026, 10, 1), kst(2026, 10, 2))

    @pytest.mark.parametrize("rule", [CALENDAR_DAY, NIGHT, BusinessDayRule(11)])
    def test_window_edges_agree_with_business_date_of(self, rule) -> None:
        for offset in range(-2, 40):
            day = date(2026, 9, 28) + timedelta(days=offset)
            start, end = business_day_window(day, rule)
            assert business_date_of(start, rule) == day
            assert business_date_of(end - timedelta(microseconds=1), rule) == day
            assert business_date_of(end, rule) == day + timedelta(days=1)


class TestCancellationAssignment:
    def test_next_day_cancellation_is_a_different_business_day_under_the_calendar_rule(
        self,
    ) -> None:
        result = assign_cancellation(kst(2026, 10, 1, 23, 50), kst(2026, 10, 2, 0, 10))
        assert result.sale_business_date == date(2026, 10, 1)
        assert result.cancel_business_date == date(2026, 10, 2)
        assert result.same_business_day is False
        assert result.days_apart == 1

    def test_the_same_pair_is_one_business_day_under_a_night_rule(self) -> None:
        result = assign_cancellation(kst(2026, 10, 1, 23, 50), kst(2026, 10, 2, 0, 10), NIGHT)
        assert result.same_business_day is True
        assert result.days_apart == 0
        assert result.cancel_business_date == date(2026, 10, 1)

    def test_a_cancellation_after_the_cutoff_moves_to_the_next_business_day(self) -> None:
        result = assign_cancellation(kst(2026, 10, 1, 22, 0), kst(2026, 10, 2, 14, 0), NIGHT)
        assert result.sale_business_date == date(2026, 10, 1)
        assert result.cancel_business_date == date(2026, 10, 2)
        assert result.days_apart == 1

    def test_a_sale_after_midnight_and_its_morning_cancellation_stay_together(self) -> None:
        result = assign_cancellation(kst(2026, 10, 2, 1, 0), kst(2026, 10, 2, 3, 0), NIGHT)
        assert result.same_business_day is True
        assert result.sale_business_date == date(2026, 10, 1)

    def test_cancellation_may_happen_at_the_same_instant_but_not_before_the_sale(self) -> None:
        moment = kst(2026, 10, 1, 12)
        assert assign_cancellation(moment, moment).same_business_day is True
        with pytest.raises(InvalidValue):
            assign_cancellation(moment, moment - timedelta(seconds=1))

    def test_a_multi_day_gap_reports_the_number_of_business_days(self) -> None:
        result = assign_cancellation(kst(2026, 10, 1, 12), kst(2026, 10, 4, 12))
        assert result.days_apart == 3


class TestBusinessPeriod:
    def test_a_calendar_week_is_aligned_under_the_calendar_rule(self) -> None:
        period = business_period(kst(2026, 10, 1), kst(2026, 10, 8))
        assert (period.first_date, period.last_date) == (date(2026, 10, 1), date(2026, 10, 7))
        assert period.day_count == 7
        assert period.aligned is True

    def test_the_same_calendar_week_is_misaligned_under_a_night_rule(self) -> None:
        period = business_period(kst(2026, 10, 1), kst(2026, 10, 8), NIGHT)
        # 10-01 00:00~04:59 는 영업일 09-30 이다. 정산서 기간이 영업일과 맞지 않는다.
        assert period.first_date == date(2026, 9, 30)
        assert period.last_date == date(2026, 10, 7)
        assert period.aligned is False

    def test_a_period_that_starts_at_the_cutoff_is_aligned_under_a_night_rule(self) -> None:
        period = business_period(kst(2026, 10, 1, 5), kst(2026, 10, 8, 5), NIGHT)
        assert (period.first_date, period.last_date) == (date(2026, 10, 1), date(2026, 10, 7))
        assert period.aligned is True

    def test_utc_inputs_are_read_in_seoul_time(self) -> None:
        period = business_period(
            datetime(2026, 9, 30, 15, 0, tzinfo=UTC), datetime(2026, 10, 1, 15, 0, tzinfo=UTC)
        )
        assert period.first_date == period.last_date == date(2026, 10, 1)
        assert period.aligned is True

    def test_a_partial_day_is_misaligned(self) -> None:
        period = business_period(kst(2026, 10, 1, 9), kst(2026, 10, 1, 18))
        assert period.day_count == 1
        assert period.aligned is False

    @pytest.mark.parametrize("delta", [timedelta(0), timedelta(seconds=-1)])
    def test_end_must_be_after_start(self, delta) -> None:
        start = kst(2026, 10, 1)
        with pytest.raises(InvalidValue):
            business_period(start, start + delta)

    def test_naive_period_is_rejected(self) -> None:
        with pytest.raises(InvalidValue):
            business_period(datetime(2026, 10, 1), datetime(2026, 10, 2))
