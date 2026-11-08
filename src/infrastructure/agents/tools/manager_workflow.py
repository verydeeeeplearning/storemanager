"""A framework tool edits the canonical GUI workflow or executes its bound run."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, Literal

from langchain.tools import ToolRuntime
from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, ConfigDict, Field

from src.domain.entities.store_workflow import (
    WorkflowConflict,
    WorkflowNotFound,
    WorkflowUnavailable,
)
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import RunContext
from src.domain.services.store_workflow_edits import MAX_EDIT_OPERATIONS
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.tools.manager_plan import _check_store


class ManagerWorkflowArguments(BaseModel):
    """The model sends intent only; the server chooses the workflow and every version value."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)
    action: Literal[
        "read",
        "status",
        "create",
        "edit",
        "undo",
        "cancel",
        "trial",
        "activate",
        "control",
        "execute",
    ]
    source_quote: str | None = Field(default=None, max_length=2000)
    definition: dict[str, Any] | None = None
    operations: list[dict[str, Any]] | None = Field(default=None, max_length=MAX_EDIT_OPERATIONS)
    change_id: str | None = Field(default=None, max_length=64)
    synthetic_inputs: dict[str, Any] | None = None
    business_date: str | None = None
    control_action: Literal["pause", "resume", "stop"] | None = None
    runtime: ToolRuntime[StoreOsContext]


_DESCRIPTION = (
    "GUI와 같은 업무 흐름을 읽고 바꿉니다. 대상 업무와 모든 버전 값은 서버가 정하므로 보내지 "
    "않습니다. read/status는 현재 정의, 허용 단계, 최근 변경안, 최근 모의 시험을 반환합니다. "
    "create는 선택한 업무가 없을 때 전체 definition으로 새 업무를 만듭니다. "
    "edit는 operations로 선택한 업무를 고칩니다. 서버가 표준 검사를 실행해 통과하면 바로 "
    "저장하고, 막히면 저장하지 않습니다. 영수증의 next를 따릅니다. "
    "operations 항목: {op:'add_node',node:{id,type,label,parameters},"
    "insert_after:{source,branch}?}, {op:'update_node',node_id,label?,parameters?}, "
    "{op:'remove_node',node_id,reconnect:true?}, {op:'connect',source,branch,target}, "
    "{op:'disconnect',source,branch}, {op:'set_title',title}, {op:'set_trigger',trigger}. "
    "branch는 'next'|'yes'|'no'입니다. 기존 단계 id는 그대로 쓰고, 새 단계는 영문자로 시작하는 "
    "새 id와 한국어 label을 씁니다. 단계 parameters는 start:{}, "
    "read:{source:'store_margin'|'store_inventory'}, "
    "calculate:{operation:'direct_cost_margin'|'inventory_shortage'}(자료 종류와 같아야 함), "
    "condition:{predicate:'data_complete'}, {predicate:'amount_below',threshold:원} 또는 "
    "{predicate:'count_above',threshold:0~1000개}, decide:{question:'1~200자 질문'}(yes/no 두 "
    "경로, Decision 답을 받지 못하면 결과 보류), verify:{check:'source_reconciliation'}, "
    "notify:{channel:'in_app'}입니다. 한 업무는 한 종류의 자료만 읽습니다. "
    "trigger={kind:'manual'} 또는 "
    "{kind:'daily',time:'HH:MM',timezone:'Asia/Seoul',weekdays:[0..6]?}. "
    "undo는 적용된 변경안을, cancel은 막힌 변경안을 처리하며 change_id를 생략하면 가장 최근 "
    "변경안입니다. trial은 synthetic_inputs={sales_krw:정수,direct_cost_krw:정수} 또는 "
    "{shortage_count:정수}에 incomplete?,stale?,decision?('yes'|'no'|'unavailable')를 더해 "
    "business_date='YYYY-MM-DD'로 합성 자료만 실행합니다. "
    "activate는 이번 메시지가 운영 적용이나 예약 실행을 요청한 경우에만 씁니다. "
    "검사 결과의 warnings와 activate 영수증의 notices는 점주에게 그대로 전합니다. "
    "decision_not_available이면 지금 이 서버에서 Decision을 쓸 수 없어 운영 실행이 Decision "
    "분기에서 결과를 보류한다고 알립니다. "
    "control은 control_action=pause/resume/stop입니다. execute는 화면에서 접수되어 "
    "requested_run_id가 있는 실행만 처리하며, 결과의 result.answer_text와 "
    "result.answer_claims를 manager_answer의 text와 margin_claims에 그대로 씁니다. "
    "영수증에 없는 저장·적용·완료를 말하지 않습니다. 외부 발송·결제·임의 코드·반복은 지원하지 "
    "않습니다."
)


def build_manager_workflow_tool(
    commands: Any, *, context: RunContext, assert_runnable: Callable[[], None]
) -> BaseTool:
    def manager_workflow(
        action: str,
        runtime: ToolRuntime[StoreOsContext],
        source_quote: str | None = None,
        definition: dict[str, Any] | None = None,
        operations: list[dict[str, Any]] | None = None,
        change_id: str | None = None,
        synthetic_inputs: dict[str, Any] | None = None,
        business_date: str | None = None,
        control_action: str | None = None,
    ) -> str:
        call_id = _check_store(runtime, context)
        try:
            result = commands.command(
                context,
                action=action,
                source_quote=source_quote,
                definition=definition,
                operations=operations,
                change_id=change_id,
                synthetic_inputs=synthetic_inputs,
                business_date=business_date,
                control_action=control_action,
                tool_call_id=call_id,
                assert_runnable=assert_runnable,
            )
        except (InvalidValue, WorkflowConflict, WorkflowNotFound, WorkflowUnavailable) as exc:
            result = {"outcome": "rejected", "reason": type(exc).__name__, "message": str(exc)}
        return json.dumps(result, ensure_ascii=False, default=str)

    return StructuredTool.from_function(
        func=manager_workflow,
        name="manager_workflow",
        args_schema=ManagerWorkflowArguments,
        description=_DESCRIPTION,
    )
