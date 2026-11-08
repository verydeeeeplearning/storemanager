"""Current, participant-only publication reads and explicit immutable receipt writes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from datetime import date

    from src.domain.entities.schedule_acknowledgement import (
        PublishedParticipantSchedule,
        ScheduleAcknowledgementCommand,
        ScheduleAcknowledgementReceipt,
        ScheduleAcknowledgementStatus,
        ScheduleObjection,
        ScheduleObjectionCommand,
        ScheduleObjectionResponse,
        ScheduleObjectionResponseCommand,
    )
    from src.domain.interfaces.ports.work_plan_authoring import AuthoringIdentity


class ScheduleAcknowledgementPort(Protocol):
    def current_for_participant(
        self,
        identity: AuthoringIdentity,
        *,
        store_id: str,
        date_from: date,
        date_to: date,
    ) -> tuple[PublishedParticipantSchedule, ...]: ...

    def acknowledge(
        self, identity: AuthoringIdentity, command: ScheduleAcknowledgementCommand
    ) -> ScheduleAcknowledgementReceipt: ...

    def status_for_manager(
        self, identity: AuthoringIdentity, *, cycle_id: str
    ) -> ScheduleAcknowledgementStatus | None: ...

    def object_to_schedule(
        self, identity: AuthoringIdentity, command: ScheduleObjectionCommand
    ) -> tuple[ScheduleObjection, bool]: ...

    def objections_for_participant(
        self, identity: AuthoringIdentity, *, store_id: str
    ) -> tuple[ScheduleObjection, ...]: ...

    def objections_for_manager(
        self, identity: AuthoringIdentity, *, cycle_id: str
    ) -> tuple[ScheduleObjection, ...]: ...

    def respond_to_objection(
        self, identity: AuthoringIdentity, command: ScheduleObjectionResponseCommand
    ) -> tuple[ScheduleObjectionResponse, bool]: ...
