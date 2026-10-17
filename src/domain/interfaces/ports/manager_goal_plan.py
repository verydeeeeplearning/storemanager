"""Port of the goal plan owner: read the plan, adopt a revision (PLAN71 R2, RT-01)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.manager_derived_task import DerivedTaskRefusal
    from src.domain.entities.manager_plan_revision import PlanChange, PlanRefusal
    from src.domain.interfaces.ports.sense import RunContext


@dataclass(frozen=True, slots=True)
class PlanStepView:
    """모델에게 보여 주는 단계. 업무 요약은 파생 업무 증인에서 읽는다."""

    step_id: str
    feature_id: str
    work_summary: str
    generation: int
    digest: str


@dataclass(frozen=True, slots=True)
class PlanSnapshot:
    goal_id: str
    revision: int
    steps: tuple[PlanStepView, ...]


@dataclass(frozen=True, slots=True)
class PlanResult:
    """채택했으면 새 계획을, 거절했으면 이유와 지금의 계획을 담는다.

    단계를 여는 데 실패한 이유(위임 없음, 한도)는 `opening_refusal`이다. 같은 채택 키의 재전송은
    replayed다.
    """

    adopted: bool
    plan: PlanSnapshot
    refusal: PlanRefusal | None = None
    opening_refusal: DerivedTaskRefusal | None = None
    replayed: bool = False


class ManagerGoalPlanPort(Protocol):
    def read(self, context: RunContext) -> PlanSnapshot:
        """The current plan of the goal this run's Case belongs to."""
        ...

    def step_current(
        self, context: RunContext, *, step_id: str, generation: int, digest: str
    ) -> bool:
        """Whether a late judgement is about the active step with this generation and digest."""
        ...

    def adopt(
        self,
        context: RunContext,
        change: PlanChange,
        *,
        expected_revision: int,
        adoption_key: str,
    ) -> PlanResult:
        """Adopt one revision on the plan head, or return why not, with the current plan."""
        ...
