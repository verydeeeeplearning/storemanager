"""기상청 단기예보 발표 시각 계산 - 순수 도메인 (연동 백로그 L6 / F033).

단기예보는 하루 8번(02, 05, 08, 11, 14, 17, 20, 23시) 발표하고, 각 발표 자료는 발표 시각 10분
뒤부터 조회된다. 아직 발표되지 않은 `base_time` 으로 조회하면 결과가 없거나 오류가 난다. 그래서
호출자는 지금 시각에서 가장 최근에 조회 가능한 발표 시각을 골라야 한다. 발표 시각표와 10분
지연은 기상청 공개 설명을 따른 것이다.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from src.domain.errors import InvalidValue
from src.domain.services.korea_time import KST

BASE_HOURS: tuple[int, ...] = (2, 5, 8, 11, 14, 17, 20, 23)
BASE_TIMES: frozenset[str] = frozenset(f"{hour:02d}00" for hour in BASE_HOURS)
_PUBLISH_DELAY = timedelta(minutes=10)


def latest_short_forecast_base(now: datetime) -> tuple[str, str]:
    """`now` 에 조회 가능한 가장 최근 발표의 (`YYYYMMDD`, `HHMM`). 시간대가 있는 시각만 받는다."""
    if now.tzinfo is None:
        raise InvalidValue("now must be timezone-aware")
    kst_now = now.astimezone(KST)
    available = kst_now - _PUBLISH_DELAY
    for day_offset in (0, 1):
        day = (available - timedelta(days=day_offset)).date()
        for hour in reversed(BASE_HOURS):
            published = datetime(day.year, day.month, day.day, hour, tzinfo=KST)
            if published <= available:
                return day.strftime("%Y%m%d"), f"{hour:02d}00"
    raise AssertionError("unreachable: 하루 안에 항상 발표 시각이 하나는 있다")  # pragma: no cover
