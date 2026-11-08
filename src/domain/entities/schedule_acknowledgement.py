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


def _bounded_text(value: object, name: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise InvalidValue(f"{name} is required and at most {limit} characters")
    return value.strip()


@dataclass(frozen=True)
class ScheduleObjectionCommand:
    """An employee's objection to the exact published content they saw."""

    confirmation_id: str
    expected_draft_version: int
    expected_content_sha256: str
    reason: str
    idempotency_key: str
    assignment_id: str | None = None

    def __post_init__(self) -> None:
        ack = ScheduleAcknowledgementCommand(
            confirmation_id=self.confirmation_id,
            expected_draft_version=self.expected_draft_version,
            expected_content_sha256=self.expected_content_sha256,
            idempotency_key=self.idempotency_key,
        )
        object.__setattr__(self, "confirmation_id", ack.confirmation_id)
        object.__setattr__(self, "reason", _bounded_text(self.reason, "reason", 1000))
        if self.assignment_id is not None:
            object.__setattr__(
                self, "assignment_id", _bounded_text(self.assignment_id, "assignment_id", 200)
            )


@dataclass(frozen=True)
class ScheduleObjectionResponseCommand:
    objection_id: str
    outcome: str
    note: str
    idempotency_key: str

    def __post_init__(self) -> None:
        try:
            object.__setattr__(self, "objection_id", str(UUID(self.objection_id)))
        except (ValueError, TypeError, AttributeError) as exc:
            raise InvalidValue("objection response requires an objection UUID") from exc
        if self.outcome not in {"noted_no_change", "revision_planned"}:
            raise InvalidValue("objection response outcome is not allowed")
        object.__setattr__(self, "note", _bounded_text(self.note, "note", 1000))
        object.__setattr__(
            self, "idempotency_key", _bounded_text(self.idempotency_key, "idempotency_key", 200)
        )


@dataclass(frozen=True)
class ScheduleObjectionResponse:
    response_id: str
    objection_id: str
    outcome: str
    note: str
    created_at: datetime


@dataclass(frozen=True)
class ScheduleObjection:
    objection_id: str
    confirmation_id: str
    cycle_id: str
    store_id: str
    draft_version: int
    staff_id: str
    assignment_id: str | None
    reason: str
    created_at: datetime
    current: bool
    response: ScheduleObjectionResponse | None = None


@dataclass(frozen=True)
class RecipientAcknowledgement:
    staff_id: str
    acknowledged_at: datetime | None


@dataclass(frozen=True)
class ScheduleAcknowledgementStatus:
    """Who has confirmed the current published version. Older versions never count."""

    confirmation_id: str
    cycle_id: str
    store_id: str
    week_start: str
    draft_version: int
    recipients: tuple[RecipientAcknowledgement, ...]

    @property
    def acknowledged_count(self) -> int:
        return sum(1 for recipient in self.recipients if recipient.acknowledged_at is not None)

    @property
    def pending_count(self) -> int:
        return len(self.recipients) - self.acknowledged_count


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
