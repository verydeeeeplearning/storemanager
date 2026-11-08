"""Bounded local-calendar slots; persisted instants and comparisons use aware UTC."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from src.domain.entities.store_workflow import _trigger
from src.domain.errors import InvalidValue

# A weekly slot can skip a DST gap; one week of searching is insufficient.
_SEARCH_DAYS = 32


def _utc(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue("예약 시각에는 시간대가 필요합니다.")
    return value.astimezone(UTC)


def _calendar(trigger: dict[str, Any]) -> ZoneInfo:
    _trigger(trigger)
    if trigger["kind"] != "daily":
        raise InvalidValue("매일 실행 업무만 예약할 수 있습니다.")
    return ZoneInfo(trigger["timezone"])


def _slot(trigger: dict[str, Any], zone: ZoneInfo, day: date) -> datetime | None:
    if day.weekday() not in trigger.get("weekdays", range(7)):
        return None
    clock = trigger.get("friday_time", trigger["time"]) if day.weekday() == 4 else trigger["time"]
    local = datetime.combine(day, time.fromisoformat(clock), tzinfo=zone)
    instant = local.astimezone(UTC)
    # A nonexistent wall time changes on roundtrip; fold=0 chooses the first repeated time.
    if instant.astimezone(zone).replace(tzinfo=None) != local.replace(tzinfo=None):
        return None
    return instant


def next_schedule_at(trigger: dict[str, Any], *, after: datetime) -> datetime:
    after = _utc(after)
    zone = _calendar(trigger)
    day = after.astimezone(zone).date()
    for offset in range(_SEARCH_DAYS):
        instant = _slot(trigger, zone, day + timedelta(days=offset))
        if instant is not None and instant > after:
            return instant
    raise InvalidValue("다음 예약 시각을 찾을 수 없습니다. 실행 요일과 시간대를 확인해 주세요.")


@dataclass(frozen=True, slots=True)
class WorkflowScheduleOccurrence:
    scheduled_for_at: datetime
    business_date: date
    next_due_at: datetime
    coalesced_from_at: datetime | None


def due_schedule(
    trigger: dict[str, Any], *, next_due_at: datetime, now: datetime
) -> WorkflowScheduleOccurrence | None:
    first, now = _utc(next_due_at), _utc(now)
    zone = _calendar(trigger)
    if first > now:
        return None
    day = now.astimezone(zone).date()
    for offset in range(_SEARCH_DAYS):
        instant = _slot(trigger, zone, day - timedelta(days=offset))
        if instant is not None and first <= instant <= now:
            return WorkflowScheduleOccurrence(
                scheduled_for_at=instant,
                business_date=instant.astimezone(zone).date() - timedelta(days=1),
                next_due_at=next_schedule_at(trigger, after=now),
                coalesced_from_at=first if first != instant else None,
            )
    raise InvalidValue("저장된 예약 시각을 확인할 수 없습니다. 업무를 다시 적용해 주세요.")
