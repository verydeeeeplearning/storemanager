"""P71-F024: 서울 영업일 경계 규칙.

영업일은 점주가 정한 마감 시각(서울 시각, 0~11시)에 시작해 24시간 동안 이어진다. 마감 시각이
0시이면 서울 달력일과 같고, 야간 영업 매장은 5시 같은 값을 쓴다. 예를 들어 마감 시각이 5시이면
10월 2일 01:30의 거래는 10월 1일 영업일에 속한다.

이 모듈은 시계를 갖지 않고, 모든 입력은 시간대가 있는 시각이다. 서울 시간대는
`korea_time.KST` 하나만 사용한다. 매장의 시간대를 새로 만들지 않는다.

정산 쪽에서 쓰는 방식은 다음과 같다.
- 거래와 취소는 `business_date_of`로 영업일을 정한다.
- 입금은 은행이 기록한 날짜이므로 영업일 규칙을 적용하지 않고 `kst_date`를 쓴다.
- 정산서 기간은 `business_period`로 영업일 범위로 바꾸고, 영업일 경계에 맞는지 확인한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Final

from src.domain.errors import InvalidValue
from src.domain.services.korea_time import KST

MAX_CUTOFF_HOUR: Final = 11
_MICROSECOND: Final = timedelta(microseconds=1)


@dataclass(frozen=True)
class BusinessDayRule:
    """영업일이 시작되는 서울 시각(정시)."""

    cutoff_hour: int = 0

    def __post_init__(self) -> None:
        value = self.cutoff_hour
        if isinstance(value, bool) or not isinstance(value, int):
            raise InvalidValue("business day cutoff hour must be an integer")
        if not 0 <= value <= MAX_CUTOFF_HOUR:
            raise InvalidValue(f"business day cutoff hour must be between 0 and {MAX_CUTOFF_HOUR}")


CALENDAR_DAY: Final = BusinessDayRule(cutoff_hour=0)
"""서울 달력일과 같은 영업일. 점주가 따로 정하지 않았을 때의 기본값이다."""


@dataclass(frozen=True)
class CancellationAssignment:
    sale_business_date: date
    cancel_business_date: date
    same_business_day: bool
    days_apart: int


@dataclass(frozen=True)
class BusinessPeriod:
    first_date: date
    last_date: date
    day_count: int
    aligned: bool


def _seoul(moment: datetime) -> datetime:
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise InvalidValue("business day needs a timezone-aware moment")
    return moment.astimezone(KST)


def business_date_of(moment: datetime, rule: BusinessDayRule = CALENDAR_DAY) -> date:
    """그 순간이 속한 영업일."""

    return (_seoul(moment) - timedelta(hours=rule.cutoff_hour)).date()


def business_day_window(
    business_date: date, rule: BusinessDayRule = CALENDAR_DAY
) -> tuple[datetime, datetime]:
    """영업일의 반열린 구간 [시작, 끝). 시각은 서울 시간대다."""

    start = datetime.combine(business_date, time(hour=rule.cutoff_hour), tzinfo=KST)
    end = datetime.combine(
        business_date + timedelta(days=1), time(hour=rule.cutoff_hour), tzinfo=KST
    )
    return start, end


def assign_cancellation(
    sold_at: datetime, cancelled_at: datetime, rule: BusinessDayRule = CALENDAR_DAY
) -> CancellationAssignment:
    """거래와 그 취소가 속한 영업일. 취소가 거래보다 앞서면 거절한다."""

    if _seoul(cancelled_at) < _seoul(sold_at):
        raise InvalidValue("a cancellation cannot happen before the sale")
    sale_day = business_date_of(sold_at, rule)
    cancel_day = business_date_of(cancelled_at, rule)
    gap = (cancel_day - sale_day).days
    return CancellationAssignment(
        sale_business_date=sale_day,
        cancel_business_date=cancel_day,
        same_business_day=gap == 0,
        days_apart=gap,
    )


def business_period(
    start_at: datetime, end_at: datetime, rule: BusinessDayRule = CALENDAR_DAY
) -> BusinessPeriod:
    """반열린 구간 [start_at, end_at)가 걸치는 영업일 범위.

    `aligned`는 구간의 양 끝이 영업일 경계에 정확히 맞는지를 뜻한다. 맞지 않으면 구간 안의 일부
    거래가 이웃 영업일에 속하므로, 영업일별 대사에서 차이가 날 수 있다.
    """

    start, end = _seoul(start_at), _seoul(end_at)
    if end <= start:
        raise InvalidValue("period end must be after its start")
    first = business_date_of(start, rule)
    last = business_date_of(end - _MICROSECOND, rule)
    aligned = (
        start == business_day_window(first, rule)[0] and end == business_day_window(last, rule)[1]
    )
    return BusinessPeriod(
        first_date=first,
        last_date=last,
        day_count=(last - first).days + 1,
        aligned=aligned,
    )
