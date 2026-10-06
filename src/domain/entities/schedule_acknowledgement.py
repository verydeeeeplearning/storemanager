"""Explicit acknowledgement of one published participant view; never execution approval."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from src.domain.errors import IllegalTransition, InvalidValue


class ScheduleAcknowledgementConflict(IllegalTransition):
    """The exact published participant content or command authority changed."""


@dataclass(frozen=True)
class ScheduleAcknowledgementCommand:
    confirmation_id: str
    expected_draft_version: int
    expected_content_sha256: str
    idempotency_key: str

    def __post_init__(self) -> None:
        try:
            confirmation = str(UUID(self.confirmation_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise InvalidValue("schedule acknowledgement requires a confirmation UUID") from exc
        object.__setattr__(self, "confirmation_id", confirmation)
        if type(self.expected_draft_version) is not int or self.expected_draft_version < 1:
            raise InvalidValue("schedule acknowledgement requires a positive version")
        if not isinstance(self.expected_content_sha256, str) or not re.fullmatch(
            r"[0-9a-f]{64}", self.expected_content_sha256
        ):
            raise InvalidValue("schedule acknowledgement requires the exact content hash")
        if (
            not isinstance(self.idempotency_key, str)
            or not self.idempotency_key.strip()
            or len(self.idempotency_key) > 200
        ):
            raise InvalidValue("schedule acknowledgement idempotency key is required")


@dataclass(frozen=True)
class ScheduleAcknowledgementReceipt:
    receipt_id: str
    confirmation_id: str
    cycle_id: str
    store_id: str
    draft_version: int
    content_sha256: str
    acknowledged_at: datetime


@dataclass(frozen=True)
class PublishedParticipantShift:
    assignment_id: str
    start_at: datetime
    end_at: datetime
    break_minutes: int
    role: str | None


@dataclass(frozen=True)
class PublishedParticipantSchedule:
    confirmation_id: str
    cycle_id: str
    store_id: str
    week_start: str
    draft_version: int
    content_sha256: str
    own_shifts: tuple[PublishedParticipantShift, ...]
    acknowledgement: ScheduleAcknowledgementReceipt | None = None
