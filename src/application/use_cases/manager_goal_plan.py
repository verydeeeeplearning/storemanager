"""목표의 계획을 읽고 수정을 채택하는 흐름 (PLAN71 R2, RT-01).

현재 run이 유효한지 확인한 뒤 저장 계층에 맡긴다. 계획 head CAS, 단계 generation, 되돌림은
저장 계층과 데이터베이스가 책임진다.
"""

from __future__ import annotations

from collections.abc import Callable

from src.domain.entities.manager_plan_revision import ADOPTION_KEY_MAX_LENGTH, PlanChange
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import RunContext
from src.domain.interfaces.ports.manager_goal_plan import (
    ManagerGoalPlanPort,
    PlanResult,
    PlanSnapshot,
)


class ManagerGoalPlans:
    def __init__(
        self, repository: ManagerGoalPlanPort, *, assert_current: Callable[[RunContext], None]
    ) -> None:
        self._repository, self._assert_current = repository, assert_current

    def read(self, context: RunContext) -> PlanSnapshot:
        self._assert_current(context)
        return self._repository.read(context)

    def adopt(
        self,
        context: RunContext,
        change: PlanChange,
        *,
        expected_revision: int,
        adoption_key: str,
    ) -> PlanResult:
        if (
            not isinstance(adoption_key, str)
            or not adoption_key.strip()
            or len(adoption_key) > ADOPTION_KEY_MAX_LENGTH
        ):
            raise InvalidValue("plan adoption requires the actual tool call identity")
        self._assert_current(context)
        return self._repository.adopt(
            context, change, expected_revision=expected_revision, adoption_key=adoption_key
        )
