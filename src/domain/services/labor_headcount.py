"""Deterministic regular-headcount calculation from Labor Standards Act decree 7-2."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date

from ..errors import InsufficientInputError

_FIVE_EMPLOYEE_THRESHOLD = 5


@dataclass(frozen=True)
class RegularHeadcountDetermination:
    average_workers: float
    operating_days: int
    days_below_threshold: int
    five_plus_applicable: bool
    rule_ref: str = "근로기준법 시행령 제7조의2"


def determine_regular_headcount(
    workers_by_operating_day: Mapping[date, Collection[str]],
) -> RegularHeadcountDetermination:
    """Use worker-days/operating-days and the statutory half-of-days override."""
    if not workers_by_operating_day:
        raise InsufficientInputError(
            "상시근로자 수 산정기간의 가동일·근로자 자료가 없음(추정 금지)"
        )
    daily_counts = [len(set(worker_ids)) for worker_ids in workers_by_operating_day.values()]
    if any(count == 0 for count in daily_counts):
        raise InsufficientInputError("가동일의 근로자 자료가 비어 있음(추정 금지)")
    operating_days = len(daily_counts)
    days_below = sum(count < _FIVE_EMPLOYEE_THRESHOLD for count in daily_counts)
    average = round(sum(daily_counts) / operating_days, 6)
    return RegularHeadcountDetermination(
        average_workers=average,
        operating_days=operating_days,
        days_below_threshold=days_below,
        five_plus_applicable=days_below * 2 < operating_days,
    )
