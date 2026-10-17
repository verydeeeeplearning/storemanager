"""점주의 구두 운영 지시를 위임 정책으로 기록하는 계약 (PLAN71 R1-A)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_conversation import ConversationAccess
    from src.domain.entities.operating_instruction import (
        OperatingInstructionDeclaration,
        OperatingInstructionReceipt,
    )
    from src.domain.interfaces.ports import RunContext


class OperatingInstructionRecorderPort(Protocol):
    def record(
        self,
        context: RunContext,
        access: ConversationAccess,
        *,
        declaration: OperatingInstructionDeclaration,
        tool_call_id: str,
    ) -> OperatingInstructionReceipt: ...
