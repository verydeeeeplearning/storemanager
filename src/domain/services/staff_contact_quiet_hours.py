"""직원 연락 야간 보류 규칙 (PLAN_70 결정 7).

한국 시간 22:00 이상 08:00 미만에는 승인된 직원 연락도 발송하지 않고 08:00 이후에 처리한다.
이 모듈은 시계를 갖지 않으며 `moment`를 받는다. 한국 시각 변환은 `korea_time.KST` 한 곳을 쓴다.

## 기존 규칙과 다른 점

- campaign의 08~21시 발송 규칙은 광고 계약이며 이 규칙과 별개다. 합치지 않는다.
- 승인된 검토 시작 시각(`not_before`)은 바꾸지 않는다. 이 모듈은 현재 시각이 보류인지,
  언제 해제되는지, 검토된 기간이 해제 전에 끝나 만료인지만 판정한다.
- 실제 발송 경계의 판정은 DB 함수 `app.staff_contact_quiet`(migration 0196)가 같은 규칙으로
  DB clock에 대해 다시 한다. 두 구현의 경계 값은 시험이 함께 고정한다.
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from enum import StrEnum
from typing import Final

from src.domain.errors import InvalidValue
from src.domain.services.korea_time import KST

QUIET_START: Final = time(22, 0)
"""이 시각부터 보류한다(포함)."""
QUIET_END: Final = time(8, 0)
"""이 시각부터 발송할 수 있다(보류 끝은 제외)."""


class StaffContactTiming(StrEnum):
    NOT_YET = "not_yet"
    SEND = "send"
    HOLD = "hold"
    EXPIRED = "expired"


def _aware(moment: datetime) -> datetime:
    if not isinstance(moment, datetime) or moment.tzinfo is None or moment.utcoffset() is None:
        raise InvalidValue("staff contact quiet hours need a timezone-aware moment")
    return moment.astimezone(UTC)


def is_staff_contact_quiet(moment: datetime) -> bool:
    """그 순간이 한국 시간 22:00 이상 또는 08:00 미만이면 참이다."""
    local = _aware(moment).astimezone(KST)
    return local.time() >= QUIET_START or local.time() < QUIET_END


def staff_contact_release_at(moment: datetime) -> datetime:
    """그 순간 이후 처음으로 발송할 수 있는 순간(UTC). 보류가 아니면 그 순간 그대로다."""
    instant = _aware(moment)
    if not is_staff_contact_quiet(instant):
        return instant
    local = instant.astimezone(KST)
    release_day = local.date() + timedelta(days=1) if local.time() >= QUIET_START else local.date()
    return datetime.combine(release_day, QUIET_END, tzinfo=KST).astimezone(UTC)


def staff_contact_sendable_start(window_start: datetime, window_end: datetime) -> datetime | None:
    """검토 기간 [시작, 끝) 안에서 처음 발송할 수 있는 순간. 없으면 None이다."""
    start, end = _aware(window_start), _aware(window_end)
    if end <= start:
        raise InvalidValue("staff contact window must have positive duration")
    release = staff_contact_release_at(start)
    return release if release < end else None


def staff_contact_timing(
    at: datetime, *, not_before: datetime, execute_before: datetime
) -> StaffContactTiming:
    """현재 시각에서의 처리 가능 상태.

    보류 중이라도 해제 시각이 검토 기간의 끝 이전이 아니면 해제될 일이 없으므로 만료다.
    """
    moment, start, end = _aware(at), _aware(not_before), _aware(execute_before)
    if moment >= end:
        return StaffContactTiming.EXPIRED
    if moment < start:
        return StaffContactTiming.NOT_YET
    if not is_staff_contact_quiet(moment):
        return StaffContactTiming.SEND
    if staff_contact_release_at(moment) >= end:
        return StaffContactTiming.EXPIRED
    return StaffContactTiming.HOLD
