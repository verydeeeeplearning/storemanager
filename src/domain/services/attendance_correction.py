"""Append-only attendance correction lifecycle for PLAN_40 F04."""

from __future__ import annotations

from enum import StrEnum

from src.domain.errors import InvalidValue


class AttendanceCorrectionState(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"
    DISPUTED = "disputed"


class AttendanceCorrectionEvent(StrEnum):
    REQUESTED = "requested"
    APPROVED = "approved"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"
    DISPUTED = "disputed"


_TRANSITIONS = {
    (None, AttendanceCorrectionEvent.REQUESTED): AttendanceCorrectionState.PENDING,
    (
        AttendanceCorrectionState.PENDING,
        AttendanceCorrectionEvent.APPROVED,
    ): AttendanceCorrectionState.APPROVED,
    (
        AttendanceCorrectionState.PENDING,
        AttendanceCorrectionEvent.REJECTED,
    ): AttendanceCorrectionState.REJECTED,
    (
        AttendanceCorrectionState.PENDING,
        AttendanceCorrectionEvent.WITHDRAWN,
    ): AttendanceCorrectionState.WITHDRAWN,
    (
        AttendanceCorrectionState.APPROVED,
        AttendanceCorrectionEvent.DISPUTED,
    ): AttendanceCorrectionState.DISPUTED,
    (
        AttendanceCorrectionState.REJECTED,
        AttendanceCorrectionEvent.DISPUTED,
    ): AttendanceCorrectionState.DISPUTED,
    (
        AttendanceCorrectionState.DISPUTED,
        AttendanceCorrectionEvent.APPROVED,
    ): AttendanceCorrectionState.APPROVED,
    (
        AttendanceCorrectionState.DISPUTED,
        AttendanceCorrectionEvent.REJECTED,
    ): AttendanceCorrectionState.REJECTED,
}


def transition_attendance_correction(
    current: AttendanceCorrectionState | None,
    event: AttendanceCorrectionEvent,
) -> AttendanceCorrectionState:
    try:
        return _TRANSITIONS[(current, event)]
    except KeyError as exc:
        raise InvalidValue(
            f"invalid attendance correction transition: {current!s} -> {event.value}"
        ) from exc
