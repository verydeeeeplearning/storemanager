"""목표의 성공 기준을 점주가 정하고 에이전트가 측정 방법을 다듬는 흐름 (PLAN71 R2, DEC-R03).

두 흐름 모두 현재 run과 접수자의 권한을 확인한 뒤 저장 계층에 맡긴다. 점주 흐름은 대화 run에서
점주 본인의 말로만 열리고, 에이전트 흐름은 서버가 묶은 업무 Case의 목표에 대해서만 열린다.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_goal_criteria import GoalCriteria, OutcomeMetric, RevisionKind
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext
from src.domain.interfaces.ports.manager_goal_criteria import (
    CriteriaChange,
    ManagerGoalCriteriaPort,
)

#: 목표의 기준을 말할 수 있는 역할. 위임 정책을 바꾸는 역할과 같다.
_STATING_ROLES = frozenset({"owner", "hq_admin"})


def _require_call_id(tool_call_id: str) -> None:
    if not isinstance(tool_call_id, str) or not 0 < len(tool_call_id) <= 200:
        raise InvalidValue("goal criteria require the actual tool call identity")


class OwnerGoalCriteria:
    def __init__(
        self,
        repository: ManagerGoalCriteriaPort,
        *,
        run_access: Callable[[RunContext], ConversationAccess],
        assert_current: Callable[[RunContext], None],
    ) -> None:
        self._repository = repository
        self._run_access, self._assert_current = run_access, assert_current

    def state(  # noqa: PLR0913
        self,
        context: RunContext,
        *,
        goal_id: str | None,
        statement_quote: str,
        metrics: tuple[OutcomeMetric, ...],
        window_start: date,
        window_end: date,
        expected_version: int | None,
        tool_call_id: str,
    ) -> CriteriaChange:
        _require_call_id(tool_call_id)
        self._assert_current(context)
        access = self._run_access(context)
        if access.role not in _STATING_ROLES:
            raise PermissionDenied("only an owner or hq_admin states a goal's criteria")
        return self._repository.set_by_owner(
            context,
            access,
            goal_id=goal_id,
            statement_quote=statement_quote,
            metrics=metrics,
            window_start=window_start,
            window_end=window_end,
            expected_version=expected_version,
            tool_call_id=tool_call_id,
        )


class AgentGoalCriteria:
    def __init__(
        self,
        repository: ManagerGoalCriteriaPort,
        *,
        assert_current: Callable[[RunContext], None],
    ) -> None:
        self._repository = repository
        self._assert_current = assert_current

    def refine(
        self,
        context: RunContext,
        *,
        kind: RevisionKind,
        build: Callable[[GoalCriteria], GoalCriteria],
        reason: str,
        tool_call_id: str,
    ) -> CriteriaChange:
        _require_call_id(tool_call_id)
        if kind is RevisionKind.OWNER_GOAL_CORRECTION:
            raise PermissionDenied("an agent cannot correct what the owner asked for")
        self._assert_current(context)
        return self._repository.refine_by_agent(
            context, kind=kind, build=build, reason=reason, tool_call_id=tool_call_id
        )
