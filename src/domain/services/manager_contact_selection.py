"""Bounded contact selection. Dispatch must still establish current DB authority."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from src.domain.errors import InvalidValue
from src.domain.services.manager_contact_preview import ContactScope


class ContactPhase(StrEnum):
    INITIAL = "initial"
    FOLLOWUP = "followup"


@dataclass(frozen=True, slots=True)
class RecipientContactState:
    recipient_id: str
    current_reply: str | None
    initial_visible: bool
    initial_recorded: bool
    followup_recorded: bool
    currently_eligible: bool
    initial_visible_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.current_reply not in {
            None,
            "available",
            "partially_available",
            "unavailable",
            "withdrawn",
            "question",
        }:
            raise InvalidValue("unknown current contact reply")
        for value in (
            self.initial_visible,
            self.initial_recorded,
            self.followup_recorded,
            self.currently_eligible,
        ):
            if type(value) is not bool:
                raise InvalidValue("contact state flags must be explicit booleans")
        if self.initial_visible != (self.initial_visible_at is not None):
            raise InvalidValue("initial visibility requires its actual time, never a guessed flag")
        if self.initial_visible_at is not None and (
            not isinstance(self.initial_visible_at, datetime)
            or self.initial_visible_at.tzinfo is None
            or self.initial_visible_at.utcoffset() is None
        ):
            raise InvalidValue("actual initial visibility time must be aware")
        if self.initial_visible and not self.initial_recorded:
            raise InvalidValue("visible initial contact needs its actual recorded evidence")
        if self.followup_recorded and not self.initial_visible:
            raise InvalidValue("followup requires actual prior visible initial contact")


def contact_recipients(
    scope: ContactScope,
    *,
    phase: ContactPhase,
    states: tuple[RecipientContactState, ...],
    at: datetime,
    frozen_followup_due_at: datetime | None,
    parent_active: bool,
) -> tuple[str, ...]:
    if not isinstance(scope, ContactScope) or not isinstance(phase, ContactPhase):
        raise InvalidValue("contact selection requires typed scope and phase")
    if scope.initial_count != 1 or scope.followup_count not in {0, 1}:
        raise InvalidValue(
            "vacancy inquiry permits initial1 and explicitly approved followup0/1 only"
        )
    if (
        type(parent_active) is not bool
        or not isinstance(at, datetime)
        or at.tzinfo is None
        or at.utcoffset() is None
    ):
        raise InvalidValue(
            "contact needs an explicit current parent status and aware current clock"
        )
    if frozen_followup_due_at is not None and (
        not isinstance(frozen_followup_due_at, datetime)
        or frozen_followup_due_at.tzinfo is None
        or frozen_followup_due_at.utcoffset() is None
    ):
        raise InvalidValue("frozen followup time must be aware")
    by_id = {state.recipient_id: state for state in states}
    if len(by_id) != len(states) or set(by_id) != set(scope.recipient_ids):
        raise InvalidValue("contact state must contain the exact reviewed recipient set once")
    if not parent_active or not scope.window_start <= at < scope.window_end:
        return ()
    if phase is ContactPhase.INITIAL:
        return tuple(
            recipient
            for recipient in scope.recipient_ids
            if (state := by_id[recipient]).currently_eligible
            and state.current_reply is None
            and not state.initial_recorded
        )
    if scope.followup_count != 1 or frozen_followup_due_at is None or scope.followup_at is None:
        return ()
    if frozen_followup_due_at != scope.followup_at:
        raise InvalidValue("frozen followup must match its publicly reviewed instant")
    if not scope.window_start < frozen_followup_due_at < scope.window_end:
        raise InvalidValue("frozen followup must fit inside reviewed contact window")
    if at < frozen_followup_due_at:
        return ()
    return tuple(
        recipient
        for recipient in scope.recipient_ids
        if (state := by_id[recipient]).currently_eligible
        and state.current_reply is None
        and state.initial_visible
        and state.initial_visible_at is not None
        and state.initial_visible_at < frozen_followup_due_at
        and not state.followup_recorded
    )
