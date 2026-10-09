"""Autonomous message intake: one wake, a source question, or a durable wait."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from src.domain.entities.manager_conversation import ConversationAccess, MessageProcessingStatus
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    ManagerAgentMessagesPort,
    ManagerAgentWakeupsPort,
)
from src.domain.interfaces.ports.manager_agent_wakeups import ManagerAgentMessageProcessingPort
from src.domain.value_objects.run_state import TERMINAL_STATES


@dataclass(frozen=True, slots=True)
class ManagerAgentMessageStep:
    status: Literal["waiting", "run_requested", "completed", "failed"]
    run_id: str | None = None
    result_message_id: str | None = None


class ProcessManagerAgentMessage:
    def __init__(
        self,
        processing: ManagerAgentMessageProcessingPort,
        wakeups: ManagerAgentWakeupsPort,
        messages: ManagerAgentMessagesPort,
        *,
        lease_seconds: int,
        max_attempts: int,
    ) -> None:
        if type(lease_seconds) is not int or not 1 <= lease_seconds <= 300:
            raise InvalidValue("manager message lease must be between 1 and 300 seconds")
        if type(max_attempts) is not int or not 1 <= max_attempts <= 20:
            raise InvalidValue("manager message attempt limit must be between 1 and 20")
        self._processing, self._wakeups, self._messages = processing, wakeups, messages
        self._lease_seconds, self._max_attempts = lease_seconds, max_attempts

    def execute(
        self,
        message_id: str,
        access: ConversationAccess,
        *,
        owner: str,
        salt_version: str,
        now: datetime,
    ) -> ManagerAgentMessageStep:
        receipt = self._processing.processing_receipt(message_id, access, now=now)
        if receipt is None:
            raise PermissionDenied("accepted manager source receipt is unavailable")
        if receipt.status is MessageProcessingStatus.COMPLETED:
            return ManagerAgentMessageStep("completed", result_message_id=receipt.result_message_id)
        if receipt.status is MessageProcessingStatus.FAILED:
            return ManagerAgentMessageStep("failed")
        bound = self._messages.bound_run(message_id, access)
        if bound is not None:
            return self._bound_step(bound, message_id, access, now)
        acquired = self._processing.claim_or_renew(
            message_id,
            access,
            owner=owner,
            expected_generation=receipt.claim_generation,
            now=now,
            lease_seconds=self._lease_seconds,
            max_attempts=self._max_attempts,
        )
        if acquired is None:
            return ManagerAgentMessageStep("waiting")
        wake = self._wakeups.ensure_message(
            message_id,
            access,
            owner=owner,
            generation=acquired.claim_generation,
            salt_version=salt_version,
        )
        if wake.status == "selection_required":
            result_id = self._messages.request_store_selection(
                message_id, access, owner=owner, generation=acquired.claim_generation
            )
            return ManagerAgentMessageStep("completed", result_message_id=result_id)
        if wake.status == "waiting":
            return ManagerAgentMessageStep("waiting")
        if wake.run_id is None:
            raise InvalidValue("manager wakeup allocated no run")
        return self._bound_step(wake.run_id, message_id, access, now)

    def _bound_step(
        self, run_id: str, message_id: str, access: ConversationAccess, now: datetime
    ) -> ManagerAgentMessageStep:
        state = self._messages.run_state(run_id, access)
        if state in TERMINAL_STATES:
            self._messages.finish_terminal(run_id, access)
            final = self._processing.processing_receipt(message_id, access, now=now)
            if final is not None and final.status is MessageProcessingStatus.COMPLETED:
                return ManagerAgentMessageStep("completed", run_id, final.result_message_id)
            return ManagerAgentMessageStep("failed", run_id)
        return ManagerAgentMessageStep("run_requested", run_id)
