"""PLAN68 D68-17: when the manager tick counts as delayed.

설정이 있다는 사실은 worker 가 실행된다는 증거가 아니다. 따라서 마지막으로 성공한 tick 시각만
근거로 삼는다. 성공 기록이 없거나 허용 간격보다 오래됐으면 처리 지연이다. 관측 시각보다
미래인 성공 기록도 시계 역전 동안 처리 지연이다.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from src.domain.errors import InvalidValue

MIN_STALE_AFTER = timedelta(minutes=1)
MAX_STALE_AFTER = timedelta(hours=24)


def is_worker_delayed(
    last_success_at: datetime | None, *, now: datetime, stale_after: timedelta
) -> bool:
    if now.tzinfo is None or now.utcoffset() is None:
        raise InvalidValue("now must be timezone-aware")
    if not MIN_STALE_AFTER <= stale_after <= MAX_STALE_AFTER:
        raise InvalidValue("worker staleness window must be bounded")
    if last_success_at is None:
        return True
    if last_success_at.tzinfo is None or last_success_at.utcoffset() is None:
        raise InvalidValue("last_success_at must be timezone-aware")
    return last_success_at > now or now - last_success_at > stale_after
