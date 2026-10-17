"""운영 run이 점주의 현재 위임 안에서 새 업무를 여는 도구 (PLAN71 R2, RM-02).

모델이 정하는 것은 어느 기능의 무슨 업무인지와 완료 조건뿐이다. 매장, 점주, 권한, 위임 근거,
부모 Case와 부모 run은 서버가 정한다. 위임이 없거나 한도를 넘으면 예외로 run을 죽이지 않고 이유를
담은 구조화된 결과를 돌려준다. 열지 못한 이유가 위임이나 한도이면 같은 요청을 다시 보내도
결과가 바뀌지 않으므로, 모델은 반복하지 않고 점주에게 묻거나 사람에게 넘긴다.
"""

from __future__ import annotations

import json
from typing import Literal

from langchain.tools import ToolRuntime
from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, ConfigDict, Field

from src.application.use_cases.manager_derived_tasks import ManagerDerivedTasks
from src.domain.entities.manager_derived_task import (
    CONDITION_MAX_COUNT,
    CONDITION_MAX_LENGTH,
    MAX_TASKS_PER_RUN,
    MAX_TASKS_PER_STORE_DAY,
    SUMMARY_MAX_LENGTH,
    DerivedTaskRefusal,
    DerivedTaskRequest,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import RunContext
from src.infrastructure.agents.context import StoreOsContext, resolve_store_id

TOOL_NAME = "manager_open_task"

_REFUSAL_MESSAGES = {
    DerivedTaskRefusal.NOT_DELEGATED: (
        "점주가 이 종류의 업무를 자동으로 맡기지 않아 열지 않았습니다. 같은 요청을 반복하지 말고, "
        "필요하면 점주에게 묻거나 사람에게 넘깁니다."
    ),
    DerivedTaskRefusal.PROHIBITED: (
        "점주가 이 종류의 업무를 자동으로 처리하지 못하게 정해 열지 않았습니다. 같은 요청을 "
        "반복하지 않습니다."
    ),
    DerivedTaskRefusal.UNSUPPORTED_FEATURE: (
        "이 업무 종류는 자동으로 열 수 없습니다. 열 수 있는 종류는 F03(근무 일정), F05(마진), "
        "F06(지원사업), F07(재고·입고 점검)입니다."
    ),
    DerivedTaskRefusal.NESTED: (
        "파생 업무 안에서는 다른 업무를 열 수 없습니다. 필요한 업무는 결과에 적어 점주가 "
        "이어서 판단하게 합니다."
    ),
    DerivedTaskRefusal.RUN_LIMIT: (
        f"이번 실행에서 열 수 있는 업무 {MAX_TASKS_PER_RUN}건을 모두 열었습니다. 더 열지 않습니다."
    ),
    DerivedTaskRefusal.STORE_DAY_LIMIT: (
        f"오늘 이 매장에서 열 수 있는 업무 {MAX_TASKS_PER_STORE_DAY}건을 모두 열었습니다. "
        "더 열지 않습니다."
    ),
    DerivedTaskRefusal.INVENTORY_TARGET_UNAVAILABLE: (
        "이 매장의 아직 충족되지 않은 재고 수요를 찾지 못했습니다. 수요를 다시 조회합니다."
    ),
}


class ManagerOpenTaskArguments(BaseModel):
    """🔒 테넌트, 행위자, 역할, 매장, 부모 Case, 위임 필드가 없다. 알 수 없는 필드는 거부한다."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)
    feature_id: Literal["F03", "F05", "F06", "F07"] = Field(
        description="F03은 근무 일정, F05는 마진, F06은 지원사업, F07은 재고·입고 점검 업무입니다."
    )
    work_summary: str = Field(
        min_length=1,
        max_length=SUMMARY_MAX_LENGTH,
        description="열려는 업무가 무엇인지 한두 문장으로 적습니다.",
    )
    completion_conditions: list[str] | None = Field(
        default=None,
        max_length=CONDITION_MAX_COUNT,
        description=f"업무가 끝났다고 볼 조건. 각 조건은 {CONDITION_MAX_LENGTH}자 이하입니다.",
    )
    runtime: ToolRuntime[StoreOsContext]
    inventory_demand_id: str | None = Field(
        default=None,
        description="F07 입고 배정 대상 수요 ID. 지정하면 서버가 목표 수량과 원장 완료 조건을 "
        "고정합니다. completion_conditions는 비워 둡니다. 생략하면 조회 업무입니다.",
    )


def build_manager_open_task_tool(service: ManagerDerivedTasks, *, context: RunContext) -> BaseTool:
    def manager_open_task(
        feature_id: str,
        work_summary: str,
        runtime: ToolRuntime[StoreOsContext],
        completion_conditions: list[str] | None = None,
        inventory_demand_id: str | None = None,
    ) -> str:
        call_id = runtime.tool_call_id
        if not isinstance(call_id, str) or not call_id.strip() or len(call_id) > 200:
            raise InvalidValue("derived task requires its injected runtime call identity")
        if resolve_store_id(runtime).value != context.identity.store_id:
            raise PermissionDenied("derived task runtime differs from the bound manager store")
        try:
            request = DerivedTaskRequest(
                feature_id,
                work_summary.strip(),
                tuple(completion_conditions or ()),
                inventory_demand_id,
            )
        except InvalidValue as exc:
            return _body("rejected", reason="invalid_request", message=str(exc))
        try:
            result = service.open(context, request, call_id)
        except ManagerContractConflict:
            return _body(
                "rejected",
                reason="call_changed",
                message="같은 도구 호출에서 요청이 달라졌습니다. 새 업무는 새 호출로 엽니다.",
            )
        if not result.opened:
            reason = result.refusal or DerivedTaskRefusal.NOT_DELEGATED
            return _body(
                "not_opened",
                reason=reason.value,
                message=_REFUSAL_MESSAGES[reason],
            )
        return _body(
            "opened",
            task_id=result.task_id,
            feature_id=result.feature_id,
            already_opened=result.replayed,
            message="점주가 맡긴 범위 안에서 새 업무를 열었습니다. 별도의 실행으로 이어서 "
            "처리합니다. 점주가 접수했다고 말하지 않습니다.",
        )

    return StructuredTool.from_function(
        func=manager_open_task,
        name=TOOL_NAME,
        args_schema=ManagerOpenTaskArguments,
        description="점검 중에 다른 기능이 처리해야 할 일을 발견했을 때, 점주가 그 종류의 업무를 "
        "자동으로 맡긴 경우에만 새 업무를 엽니다. 결과(outcome)가 opened가 아니면 열렸다고 말하지 "
        "않고, 이유(reason)가 위임이나 한도이면 같은 요청을 반복하지 않습니다. 한 번의 실행에서 "
        f"{MAX_TASKS_PER_RUN}건까지 열 수 있고, 열린 업무 안에서는 다른 업무를 열 수 없습니다.",
    )


def _body(outcome: str, **fields: object) -> str:
    return json.dumps({"outcome": outcome, **fields}, ensure_ascii=False)
