"""운영 run이 목표의 계획을 읽고 고치는 도구 두 개 (PLAN71 R2, RT-01).

`manager_read_plan`은 지금 계획의 revision과 활성 단계를 돌려준다. `manager_revise_plan`은 읽은
revision을 함께 내고, 단계를 더하거나 취소한다. 그사이 다른 수정이 채택되었으면 거절하고 지금 계획을
함께 돌려주므로, 모델은 다시 읽지 않아도 필요한 차이만 다시 낼 수 있다. 취소와 채택의 원자성, 위임,
한도는 서버가 정한다. 모델이 정하는 것은 어느 단계를 더하고 어느 단계를 취소하는지뿐이다.
"""

from __future__ import annotations

import json
from typing import Literal

from langchain.tools import ToolRuntime
from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.manager_goal_plan import ManagerGoalPlans
from src.domain.entities.manager_derived_task import (
    CONDITION_MAX_COUNT,
    MAX_TASKS_PER_RUN,
    MAX_TASKS_PER_STORE_DAY,
    SUMMARY_MAX_LENGTH,
    DerivedTaskRefusal,
    DerivedTaskRequest,
)
from src.domain.entities.manager_plan_revision import (
    MAX_ACTIVE_STEPS,
    MAX_STEPS_ADDED,
    MAX_STEPS_CANCELLED,
    PlanChange,
    PlanRefusal,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext
from src.domain.interfaces.ports.manager_goal_plan import PlanSnapshot
from src.infrastructure.agents.context import StoreOsContext, resolve_store_id

READ_TOOL_NAME = "manager_read_plan"
REVISE_TOOL_NAME = "manager_revise_plan"

_PLAN_REFUSAL_MESSAGES = {
    PlanRefusal.STALE_PLAN: (
        "그사이 계획이 바뀌어 적용하지 않았습니다. 돌려준 지금 계획을 보고 "
        "필요한 차이만 다시 냅니다."
    ),
    PlanRefusal.NO_CHANGE: "더하거나 취소할 단계가 없어 바꾸지 않았습니다.",
    PlanRefusal.UNKNOWN_STEP: (
        "계획에 없는 단계라 취소하지 않았습니다. 지금 계획의 step_id를 씁니다."
    ),
    PlanRefusal.STEP_NOT_ACTIVE: "이미 취소된 단계입니다. 지금 계획을 확인합니다.",
    PlanRefusal.STEP_NOT_CANCELLABLE: (
        "이미 진행 중이어서 취소할 수 없는 단계입니다. 그대로 두고 필요한 후속 업무를 따로 엽니다."
    ),
    PlanRefusal.DUPLICATE_STEP: (
        "같은 기능과 같은 요약, 같은 완료 조건의 단계가 이미 있어 더하지 않았습니다. 같은 단계는 "
        "그대로 유지됩니다."
    ),
    PlanRefusal.TOO_MANY_ADDED: f"한 번에 더할 수 있는 단계는 {MAX_STEPS_ADDED}개까지입니다.",
    PlanRefusal.TOO_MANY_STEPS: f"활성 단계는 {MAX_ACTIVE_STEPS}개까지입니다. 취소한 뒤 더합니다.",
}
_OPENING_REFUSAL_MESSAGES = {
    DerivedTaskRefusal.INVENTORY_TARGET_UNAVAILABLE: (
        "현재 매장에서 재고 수요를 확인할 수 없어 단계를 더하지 않았습니다. "
        "수요 ID와 현재 상태를 다시 조회합니다."
    ),
    DerivedTaskRefusal.NOT_DELEGATED: (
        "점주가 이 종류의 업무를 자동으로 맡기지 않아 단계를 더하지 않았습니다. 같은 요청을 "
        "반복하지 않습니다."
    ),
    DerivedTaskRefusal.PROHIBITED: (
        "점주가 이 종류의 업무를 자동으로 처리하지 못하게 정해 단계를 더하지 않았습니다."
    ),
    DerivedTaskRefusal.UNSUPPORTED_FEATURE: (
        "이 업무 종류는 자동으로 열 수 없습니다. 열 수 있는 종류는 F03, F05, F06, F07입니다."
    ),
    DerivedTaskRefusal.NESTED: "파생 업무 안에서는 계획을 고칠 수 없습니다.",
    DerivedTaskRefusal.RUN_LIMIT: (
        f"이번 실행에서 열 수 있는 업무 {MAX_TASKS_PER_RUN}건을 넘어 단계를 더하지 않았습니다."
    ),
    DerivedTaskRefusal.STORE_DAY_LIMIT: (
        f"오늘 이 매장에서 열 수 있는 업무 {MAX_TASKS_PER_STORE_DAY}건을 넘어 "
        "단계를 더하지 않았습니다."
    ),
}


class StepRequestArgument(BaseModel):
    model_config = ConfigDict(extra="forbid")
    feature_id: Literal["F03", "F05", "F06", "F07"] = Field(
        description="F03은 근무 일정, F05는 마진, F06은 지원사업, F07은 재고·입고 점검 업무입니다."
    )
    work_summary: str = Field(min_length=1, max_length=SUMMARY_MAX_LENGTH)
    completion_conditions: list[str] | None = Field(default=None, max_length=CONDITION_MAX_COUNT)


class ManagerReadPlanArguments(BaseModel):
    """🔒 목표, 테넌트, 행위자, 매장 필드가 없다. 목표는 서버가 묶은 업무에서 정한다."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)
    runtime: ToolRuntime[StoreOsContext]


class ManagerRevisePlanArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)
    expected_revision: int = Field(
        ge=0, description="manager_read_plan으로 읽은 계획의 revision. 첫 계획이면 0입니다."
    )
    add: list[StepRequestArgument] | None = Field(default=None, max_length=MAX_STEPS_ADDED)
    cancel: list[str] | None = Field(default=None, max_length=MAX_STEPS_CANCELLED)
    runtime: ToolRuntime[StoreOsContext]


def _body(outcome: str, **fields: object) -> str:
    return json.dumps({"outcome": outcome, **fields}, ensure_ascii=False)


def _plan_fields(plan: PlanSnapshot) -> dict[str, object]:
    return {
        "revision": plan.revision,
        "steps": [
            {
                "step_id": step.step_id,
                "feature_id": step.feature_id,
                "work_summary": step.work_summary,
                "generation": step.generation,
            }
            for step in plan.steps
        ],
    }


def _check_store(runtime: ToolRuntime[StoreOsContext], context: RunContext) -> str:
    call_id = runtime.tool_call_id
    if not isinstance(call_id, str) or not call_id.strip() or len(call_id) > 200:
        raise InvalidValue("plan tools require their injected runtime call identity")
    if resolve_store_id(runtime).value != context.identity.store_id:
        raise PermissionDenied("plan runtime differs from the bound manager store")
    return call_id


def build_manager_read_plan_tool(service: ManagerGoalPlans, *, context: RunContext) -> BaseTool:
    def manager_read_plan(runtime: ToolRuntime[StoreOsContext]) -> str:
        _check_store(runtime, context)
        return _body("plan", **_plan_fields(service.read(context)))

    return StructuredTool.from_function(
        func=manager_read_plan,
        name=READ_TOOL_NAME,
        args_schema=ManagerReadPlanArguments,
        description="맡은 업무가 속한 목표의 지금 계획(revision과 활성 단계)을 읽습니다. 계획을 "
        "고치기 전에 읽고, 돌려받은 revision을 manager_revise_plan에 그대로 넣습니다.",
    )


def build_manager_revise_plan_tool(service: ManagerGoalPlans, *, context: RunContext) -> BaseTool:
    def manager_revise_plan(
        expected_revision: int,
        runtime: ToolRuntime[StoreOsContext],
        add: list[StepRequestArgument] | None = None,
        cancel: list[str] | None = None,
    ) -> str:
        call_id = _check_store(runtime, context)
        try:
            change = PlanChange(
                add=tuple(
                    DerivedTaskRequest(
                        step.feature_id,
                        step.work_summary.strip(),
                        tuple(step.completion_conditions or ()),
                    )
                    for step in (
                        s if isinstance(s, StepRequestArgument) else StepRequestArgument(**s)
                        for s in (add or [])
                    )
                ),
                cancel=tuple(cancel or ()),
            )
        except InvalidValue as exc:
            return _body("rejected", reason="invalid_request", message=str(exc))
        try:
            result = service.adopt(
                context, change, expected_revision=expected_revision, adoption_key=call_id
            )
        except ManagerContractConflict:
            return _body(
                "rejected",
                reason="call_changed",
                message="같은 도구 호출에서 계획 수정이 달라졌습니다. 새 수정은 새 호출로 냅니다.",
            )
        if result.adopted:
            return _body(
                "adopted",
                already_adopted=result.replayed,
                message="계획 수정을 채택했습니다. 건드리지 않은 단계는 그대로 이어집니다. "
                "점주가 접수했다고 말하지 않습니다.",
                **_plan_fields(result.plan),
            )
        if result.opening_refusal is not None:
            reason = result.opening_refusal.value
            message = _OPENING_REFUSAL_MESSAGES[result.opening_refusal]
        else:
            refusal = result.refusal or PlanRefusal.NO_CHANGE
            reason, message = refusal.value, _PLAN_REFUSAL_MESSAGES[refusal]
        return _body("not_adopted", reason=reason, message=message, **_plan_fields(result.plan))

    return StructuredTool.from_function(
        func=manager_revise_plan,
        name=REVISE_TOOL_NAME,
        args_schema=ManagerRevisePlanArguments,
        description="목표의 계획에 단계를 더하거나 취소합니다. 먼저 manager_read_plan으로 읽은 "
        "revision을 expected_revision에 넣습니다. 결과(outcome)가 adopted가 아니면 바뀌었다고 "
        "말하지 않고, 돌려준 지금 계획에서 필요한 차이만 다시 냅니다. 점주가 해당 업무 종류를 "
        f"자동으로 맡긴 경우에만 단계를 더할 수 있고, 한 번에 {MAX_STEPS_ADDED}개까지 더합니다.",
    )
