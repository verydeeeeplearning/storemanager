"""Typed finite recurring review; these values confer no activation authority."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from src.domain.entities.manager_intelligence import ManagerInterpretationItem
from src.domain.entities.manager_intent import ManagerIntentKind, ManagerIntentPayload
from src.domain.entities.manager_responsibility import _aware
from src.domain.entities.wakeup_commitment import MAX_WAKEUP_HORIZON, MIN_RECURRENCE_SECONDS
from src.domain.errors import InvalidValue


class ResponsibilityRestartMode(StrEnum):
    LATEST_ONLY = "latest_only"


@dataclass(frozen=True, slots=True)
class ManagerResponsibilitySchedule:
    starts_at: datetime
    ends_at: datetime
    recurrence_seconds: int
    restart_mode: ResponsibilityRestartMode

    def __post_init__(self) -> None:
        _aware(self.starts_at, "responsibility schedule start")
        _aware(self.ends_at, "responsibility schedule end")
        if not timedelta(0) < self.ends_at - self.starts_at <= MAX_WAKEUP_HORIZON:
            raise InvalidValue("responsibility requires a finite bounded review window")
        if (
            type(self.recurrence_seconds) is not int
            or not MIN_RECURRENCE_SECONDS
            <= self.recurrence_seconds
            <= MAX_WAKEUP_HORIZON.total_seconds()
        ):
            raise InvalidValue("responsibility recurrence must use the bounded wakeup cadence")
        if self.restart_mode is not ResponsibilityRestartMode.LATEST_ONLY:
            raise InvalidValue("responsibility requires the explicit supported restart mode")


@dataclass(frozen=True, slots=True, kw_only=True)
class ManagerRecurringInterpretationItem(ManagerInterpretationItem):
    schedule: ManagerResponsibilitySchedule

    def __post_init__(self) -> None:
        ManagerInterpretationItem.__post_init__(self)
        if self.kind is not ManagerIntentKind.RESPONSIBILITY or not isinstance(
            self.schedule, ManagerResponsibilitySchedule
        ):
            raise InvalidValue("recurring interpretation requires a typed responsibility schedule")
        if self.due_at is not None:
            raise InvalidValue("a recurring window cannot also carry a one-off deadline")


@dataclass(frozen=True, slots=True, kw_only=True)
class ManagerRecurringIntentPayload(ManagerIntentPayload):
    schema_version: int = 3
    schedule: ManagerResponsibilitySchedule

    def _validate_schema_version(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 3:
            raise InvalidValue("recurring intent requires an explicit v3 review")

    def __post_init__(self) -> None:
        ManagerIntentPayload.__post_init__(self)
        if self.kind is not ManagerIntentKind.RESPONSIBILITY or not isinstance(
            self.schedule, ManagerResponsibilitySchedule
        ):
            raise InvalidValue("recurring review requires a typed responsibility schedule")
        if self.due_at is not None:
            raise InvalidValue("a recurring window cannot also carry a one-off deadline")


def latest_reviewed_slot(
    schedule: ManagerResponsibilitySchedule, *, now: datetime
) -> tuple[int, datetime] | None:
    """Finite slot arithmetic for the durable owner, never a scheduling or effect write.

    Missed slots merge into the latest reviewed slot. A durable occurrence key
    must include this ordinal and the acceptance/version; a restart cannot reset
    the first slot to its own host clock. Window closure does not prove success.
    """
    if not isinstance(schedule, ManagerResponsibilitySchedule):
        raise InvalidValue("slot calculation requires the exact reviewed schedule")
    _aware(now, "responsibility slot source clock")
    if not schedule.starts_at <= now < schedule.ends_at:
        return None
    interval = timedelta(seconds=schedule.recurrence_seconds)
    number = (now - schedule.starts_at) // interval
    return number, schedule.starts_at + number * interval


def is_plannable_item(value: ManagerInterpretationItem) -> bool:
    """An old opaque responsibility remains closed to the private plan owner."""
    return value.kind is ManagerIntentKind.TASK or isinstance(
        value, ManagerRecurringInterpretationItem
    )


def is_plannable_payload(value: ManagerIntentPayload) -> bool:
    return value.kind is ManagerIntentKind.TASK or isinstance(value, ManagerRecurringIntentPayload)
