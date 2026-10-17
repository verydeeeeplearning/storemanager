"""목표의 계획 수정과 단계의 현재성 (PLAN71 R2, RT-01, REV-03/04).

목표를 맡은 매니저는 일하다가 계획을 바꿔야 할 때가 있다. 예를 들어 원두 마진 점검 업무를 취소하고
다른 업무로 바꾸거나, 새 업무를 더한다. 두 run이 같은 계획을 보고 서로 다른 수정을 동시에 내면,
하나만 현재 계획이 되어야 한다. 그리고 취소된 단계에 대한 늦은 판단이나 결과가 나중에 도착해도
새 효과를 만들지 못해야 한다. 이 모듈은 그 규칙을 정한다.

1. 계획 수정은 읽은 계획의 revision을 함께 낸다. 그사이 다른 수정이 채택되었으면 거절한다.
2. 수정은 단계를 더하거나 취소한다. 건드리지 않은 단계는 같은 단계, 같은 generation으로 계속한다.
   무관한 단계는 이 수정 때문에 멈추지 않는다.
3. 단계의 의미(기능, 업무 요약, 완료 조건)는 digest로 식별한다. 이미 있는 단계와 같은 의미의 단계를
   또 더하지 않는다. 의미가 바뀌는 수정은 옛 단계를 취소하고 새 단계를 더하는 것이다.
4. 취소하면 단계의 generation이 올라간다. 그 단계에 대한 늦은 판단은 옛 generation을 들고
   오므로 현재 단계와 맞지 않아 쓰이지 않는다. 같은 단계, 같은 generation, 같은 digest일 때만
   늦은 판단을 재사용할 수 있다.

이 모듈은 시계와 저장소를 갖지 않는다. 읽은 계획의 상태는 호출자가 넘긴다.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from src.domain.entities.manager_derived_task import MAX_TASKS_PER_RUN, DerivedTaskRequest
from src.domain.entities.manager_responsibility import _integer, _uuid
from src.domain.entities.source_event_receipt import source_payload_hash
from src.domain.errors import InvalidValue

#: 한 계획에서 동시에 활성인 단계의 상한. 같은 숫자가 migration의 검사에도 있다.
MAX_ACTIVE_STEPS = 8
#: 한 번의 수정이 더할 수 있는 단계. 파생 업무를 run 하나가 열 수 있는 수와 같다.
MAX_STEPS_ADDED = MAX_TASKS_PER_RUN
MAX_STEPS_CANCELLED = MAX_ACTIVE_STEPS
ADOPTION_KEY_MAX_LENGTH = 200


class StepState(StrEnum):
    ACTIVE = "active"
    CANCELLED = "cancelled"


class PlanRefusal(StrEnum):
    """계획 수정을 채택하지 않은 이유. 호출한 run은 최신 계획을 읽고 필요한 차이만 다시 낸다."""

    STALE_PLAN = "stale_plan"
    NO_CHANGE = "no_change"
    UNKNOWN_STEP = "unknown_step"
    STEP_NOT_ACTIVE = "step_not_active"
    #: 단계의 Case가 이미 진행되어 취소할 수 없다. 저장 계층이 Case 상태로 알려 준다.
    STEP_NOT_CANCELLABLE = "step_not_cancellable"
    DUPLICATE_STEP = "duplicate_step"
    TOO_MANY_ADDED = "too_many_added"
    TOO_MANY_STEPS = "too_many_steps"


def step_digest(request: DerivedTaskRequest) -> str:
    """단계의 의미 키. 표현이 아니라 기능, 업무 요약, 완료 조건이 같으면 같은 단계다."""
    return source_payload_hash(
        {
            "feature_id": request.feature_id,
            "work_summary": request.work_summary,
            "completion_conditions": list(request.completion_conditions),
        }
    )


@dataclass(frozen=True, slots=True)
class PlanStep:
    step_id: str
    task_id: str
    child_case_id: str
    digest: str
    generation: int
    state: StepState
    added_in: int
    cancelled_in: int | None = None

    def __post_init__(self) -> None:
        for value, what in (
            (self.step_id, "plan step"),
            (self.task_id, "plan step task"),
            (self.child_case_id, "plan step Case"),
        ):
            _uuid(value, what)
        _integer(self.generation, "plan step generation", 1)
        _integer(self.added_in, "plan step revision", 1)
        if not isinstance(self.state, StepState):
            raise InvalidValue("plan step needs its closed state")
        if (self.state is StepState.CANCELLED) != (self.cancelled_in is not None):
            raise InvalidValue("a cancelled step names the revision that cancelled it")


@dataclass(frozen=True, slots=True)
class PlanState:
    """읽은 계획. revision 0은 아직 채택된 계획이 없다는 뜻이다."""

    goal_id: str
    head_revision: int
    steps: tuple[PlanStep, ...] = ()

    def __post_init__(self) -> None:
        _uuid(self.goal_id, "plan goal")
        _integer(self.head_revision, "plan head revision", 0)
        if len({step.step_id for step in self.steps}) != len(self.steps):
            raise InvalidValue("plan step ids are unique")

    @property
    def active(self) -> tuple[PlanStep, ...]:
        return tuple(step for step in self.steps if step.state is StepState.ACTIVE)

    def step(self, step_id: str) -> PlanStep | None:
        return next((item for item in self.steps if item.step_id == step_id), None)


@dataclass(frozen=True, slots=True)
class PlanChange:
    add: tuple[DerivedTaskRequest, ...] = ()
    cancel: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.add, tuple) or not isinstance(self.cancel, tuple):
            raise InvalidValue("a plan change carries immutable step lists")
        if any(not isinstance(item, DerivedTaskRequest) for item in self.add):
            raise InvalidValue("added steps are task requests")
        for step_id in self.cancel:
            _uuid(step_id, "cancelled step")
        if len(set(self.cancel)) != len(self.cancel):
            raise InvalidValue("a step is cancelled once per change")


@dataclass(frozen=True, slots=True)
class PlanDecision:
    adopted: bool
    refusal: PlanRefusal | None = None
    revision: int | None = None
    retained: tuple[str, ...] = ()
    cancelled: tuple[str, ...] = ()
    added: tuple[DerivedTaskRequest, ...] = ()


def _refuse(refusal: PlanRefusal) -> PlanDecision:
    return PlanDecision(False, refusal)


def decide_plan_adoption(
    state: PlanState, change: PlanChange, *, expected_revision: int
) -> PlanDecision:
    """계획 수정을 채택할 수 있는지 정한다. 채택하면 다음 revision과 유지하는 단계를 담는다."""
    _integer(expected_revision, "expected plan revision", 0)
    if expected_revision != state.head_revision:
        return _refuse(PlanRefusal.STALE_PLAN)
    if not change.add and not change.cancel:
        return _refuse(PlanRefusal.NO_CHANGE)
    if len(change.add) > MAX_STEPS_ADDED:
        return _refuse(PlanRefusal.TOO_MANY_ADDED)
    for step_id in change.cancel:
        step = state.step(step_id)
        if step is None:
            return _refuse(PlanRefusal.UNKNOWN_STEP)
        if step.state is not StepState.ACTIVE:
            return _refuse(PlanRefusal.STEP_NOT_ACTIVE)
    held = {step.digest for step in state.active}
    added: set[str] = set()
    for request in change.add:
        digest = step_digest(request)
        if digest in held or digest in added:
            return _refuse(PlanRefusal.DUPLICATE_STEP)
        added.add(digest)
    retained = tuple(step.step_id for step in state.active if step.step_id not in change.cancel)
    if len(retained) + len(change.add) > MAX_ACTIVE_STEPS:
        return _refuse(PlanRefusal.TOO_MANY_STEPS)
    return PlanDecision(
        True,
        None,
        state.head_revision + 1,
        retained,
        tuple(change.cancel),
        tuple(change.add),
    )


def step_is_current(state: PlanState, *, step_id: str, generation: int, digest: str) -> bool:
    """늦게 도착한 판단이나 결과가 현재 단계에 대한 것인가. 셋이 모두 맞아야 쓴다."""
    step = state.step(step_id)
    return (
        step is not None
        and step.state is StepState.ACTIVE
        and step.generation == generation
        and step.digest == digest
    )


__all__ = [
    "ADOPTION_KEY_MAX_LENGTH",
    "MAX_ACTIVE_STEPS",
    "MAX_STEPS_ADDED",
    "MAX_STEPS_CANCELLED",
    "PlanChange",
    "PlanDecision",
    "PlanRefusal",
    "PlanState",
    "PlanStep",
    "StepState",
    "decide_plan_adoption",
    "step_digest",
    "step_is_current",
]
