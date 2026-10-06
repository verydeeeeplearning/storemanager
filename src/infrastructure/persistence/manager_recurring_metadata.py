"""Decode immutable stored recurring metadata, never provider responses."""

from datetime import datetime
from typing import Any

from src.domain.entities.manager_recurring_intent import (
    ManagerResponsibilitySchedule,
    ResponsibilityRestartMode,
)
from src.domain.errors import InvalidValue


def decode_recurring_schedule(raw: dict[str, Any]) -> ManagerResponsibilitySchedule:
    if not isinstance(raw, dict) or set(raw) != {
        "starts_at",
        "ends_at",
        "recurrence_seconds",
        "restart_mode",
    }:
        raise InvalidValue("stored recurring schedule requires exact reviewed fields")
    return ManagerResponsibilitySchedule(
        datetime.fromisoformat(raw["starts_at"]),
        datetime.fromisoformat(raw["ends_at"]),
        raw["recurrence_seconds"],
        ResponsibilityRestartMode(raw["restart_mode"]),
    )
