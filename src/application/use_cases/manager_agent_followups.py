"""Current guarded manager commands; transactional evidence remains repository owned."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import RunContext
from src.domain.services.loop_limits import FRAMEWORK_LIMIT_KINDS

if TYPE_CHECKING:
    from src.domain.entities.manager_agent_followup import ManagerAgentCaseToolReceipt
    from src.domain.entities.manager_case import ManagerCase
    from src.domain.entities.wakeup_commitment import WakeupCommitment
    from src.domain.interfaces.ports import ManagerAgentCaseToolsPort


class ManagerAgentFollowups:
    def __init__(
        self,
        repository: ManagerAgentCaseToolsPort,
        *,
        assert_current: Callable[[RunContext], None],
    ) -> None:
        self._repository, self._assert_current = repository, assert_current

    def schedule_check(
        self,
        context: RunContext,
        case_id: str,
        due_at: datetime,
        tool_call_id: str,
    ) -> WakeupCommitment:
        self._assert_current(context)
        return self._repository.schedule_check(context, case_id, due_at, tool_call_id)

    def record_result(
        self,
        context: RunContext,
        case_id: str,
        summary: str,
        tool_call_id: str,
    ) -> ManagerCase:
        self._assert_current(context)
        return self._repository.record_result(context, case_id, summary, tool_call_id)

    def complete_case(
        self,
        context: RunContext,
        case_id: str,
        tool_call_id: str,
    ) -> ManagerCase:
        self._assert_current(context)
        return self._repository.complete_case(context, case_id, tool_call_id)

    def ask_owner(
        self,
        context: RunContext,
        case_id: str,
        question: str,
        tool_call_id: str,
        *,
        conflicting_instructions: bool = False,
        question_purpose: str = "facts",
        artifact_ref: str | None = None,
        expected_interaction_version: int | None = None,
    ) -> ManagerCase:
        self._assert_current(context)
        if (
            question_purpose == "facts"
            and artifact_ref is None
            and expected_interaction_version is None
        ):
            return self._repository.ask_owner(
                context,
                case_id,
                question,
                tool_call_id,
                conflicting_instructions=conflicting_instructions,
            )
        return self._repository.ask_owner(
            context,
            case_id,
            question,
            tool_call_id,
            conflicting_instructions=conflicting_instructions,
            question_purpose=question_purpose,
            artifact_ref=artifact_ref,
            expected_interaction_version=expected_interaction_version,
        )

    def handover(
        self,
        context: RunContext,
        case_id: str,
        reason_code: str,
        tool_call_id: str,
    ) -> ManagerCase:
        self._assert_current(context)
        return self._repository.handover(context, case_id, reason_code, tool_call_id)

    def handover_after_limit(self, context: RunContext, reason_code: str) -> ManagerCase | None:
        if reason_code not in FRAMEWORK_LIMIT_KINDS:
            raise InvalidValue("unknown framework manager limit")
        self._assert_current(context)
        return self._repository.handover_after_limit(context, reason_code)

    def terminal_receipt(self, context: RunContext) -> ManagerAgentCaseToolReceipt | None:
        return self._repository.terminal_receipt(context)

    def recover_terminal_receipt(self, context: RunContext) -> ManagerAgentCaseToolReceipt | None:
        return self._repository.recover_terminal_receipt(context)
