"""지원사업 마감 알림 시점과 하루 1회 점검 시점 (PLAN_70 Phase 3 D-03 · SPEC §9.4 MON-03).

순수 규칙이다. 시계를 갖지 않고 `today`, `moment` 를 받는다.

## 무엇을 정하는가

1. **알림 날**: 마감까지 **정확히** 7일 또는 3일 남은 날에만 알린다. 6일 남은 날이나 4일 남은
   날에는 알리지 않는다. 마감이 지난 공고와 마감일을 모르는 공고도 알리지 않는다.
2. **점검 시각**: 점검은 한국 시각 오전 9시 이후에 하루 한 번 돈다. 한국의 하루는 서버의 UTC
   날짜와 9시간 어긋나므로 날짜와 시각은 모두 한국 달력으로 판정한다
   (`korea_time` 이 이 레포에서 '한국의 오늘'을 정하는 유일한 자리다).

## 하지 않는 것

알림은 앱 안 알림까지만이다. 자격 확정이나 신청서 제출 경로는 이 모듈에 없다(T3).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Final

from src.domain.services.grant_match import days_to_deadline
from src.domain.services.korea_time import KST, kst_date

DEADLINE_ALERT_DAYS: Final[tuple[int, ...]] = (7, 3)
"""마감까지 남은 날이 이 값일 때만 알린다 (SPEC MON-03 출력: D-7/D-3 알림)."""

SWEEP_START_HOUR_KST: Final[int] = 9
"""점검을 시작하는 한국 시각(시). 한밤중에 알림이 쌓이지 않게 아침으로 둔다."""


def alert_days_left(
    apply_end: str | None,
    *,
    today: date,
    alert_days: tuple[int, ...] = DEADLINE_ALERT_DAYS,
) -> int | None:
    """오늘이 알림 날이면 남은 날수를, 아니면 `None` 을 돌려준다.

    마감일의 해석은 `grant_match.parse_apply_end` 하나가 한다. 하이픈이 든 날짜(`2026-07-01`)와
    붙여 쓴 날짜(`20260701`)를 모두 받고, 모르는 형식은 마감일 미상으로 보아 알리지 않는다.
    """
    remaining = days_to_deadline(apply_end, today=today)
    if remaining is None or remaining not in alert_days:
        return None
    return remaining


def sweep_date(moment: datetime) -> date:
    """그 순간의 한국 달력 날짜. 점검 기록의 기준일이다. tz 없는 시각은 거부한다."""
    return kst_date(moment)


def is_sweep_due(moment: datetime) -> bool:
    """한국 시각이 점검 시작 시각 이후인가. tz 없는 시각은 거부한다."""
    kst_date(moment)  # tz 없는 시각을 여기서 거부한다.
    return moment.astimezone(KST).hour >= SWEEP_START_HOUR_KST
