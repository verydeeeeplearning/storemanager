"""점주의 구두 운영 지시 기록. 현재 run과 접수자의 권한을 확인한 뒤 저장 계층에 맡긴다."""

from __future__ import annotations

from collections.abc import Callable

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.operating_instruction import (
    OperatingInstructionDeclaration,
    OperatingInstructionReceipt,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import OperatingInstructionRecorderPort, RunContext

#: 정책을 바꿀 수 있는 역할. 화면의 위임 정책 API와 같다.
_DELEGATING_ROLES = frozenset({"owner", "hq_admin"})


class OperatingInstructions:
    def __init__(
        self,
        recorder: OperatingInstructionRecorderPort,
        *,
        run_access: Callable[[RunContext], ConversationAccess],
        assert_current: Callable[[RunContext], None],
    ) -> None:
        self._recorder = recorder
        self._run_access, self._assert_current = run_access, assert_current

    def record(
        self,
        context: RunContext,
        *,
        declaration: OperatingInstructionDeclaration,
        tool_call_id: str,
    ) -> OperatingInstructionReceipt:
        if not isinstance(tool_call_id, str) or not 0 < len(tool_call_id) <= 200:
            raise InvalidValue("operating instruction requires its actual tool call identity")
        self._assert_current(context)
        access = self._run_access(context)
        if access.role not in _DELEGATING_ROLES:
            raise PermissionDenied("only an owner or hq_admin can delegate by instruction")
        return self._recorder.record(
            context, access, declaration=declaration, tool_call_id=tool_call_id
        )
