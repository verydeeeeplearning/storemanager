"""Only a selected Task's owner-message mode/quote are supplied by the model."""

from __future__ import annotations

import json
from typing import Literal

from langchain.tools import ToolRuntime
from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, ConfigDict, Field

from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.entities.operating_instruction import QuoteNotInSource
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerMessageTaskCommandsPort, RunContext
from src.infrastructure.agents.context import StoreOsContext, resolve_store_id


class ManagerTaskInteractionArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)
    mode: Literal["autonomous", "collaborative"]
    source_quote: str = Field(min_length=1, max_length=2000)
    runtime: ToolRuntime[StoreOsContext]


def build_manager_task_interaction_tool(
    commands: ManagerMessageTaskCommandsPort, *, context: RunContext
) -> BaseTool:
    def change_task_interaction(
        mode: Literal["autonomous", "collaborative"],
        source_quote: str,
        runtime: ToolRuntime[StoreOsContext],
    ) -> str:
        if resolve_store_id(runtime).value != context.identity.store_id:
            raise PermissionDenied("Task instruction runtime differs from its frozen store")
        call_id = runtime.tool_call_id
        if not isinstance(call_id, str) or not call_id.strip() or len(call_id) > 200:
            raise InvalidValue("Task instruction requires its injected call identity")
        try:
            result = commands.change(
                context, mode=mode, source_quote=source_quote, tool_call_id=call_id
            )
        except QuoteNotInSource:
            return json.dumps({"status": "refused", "reason": "unquoted_instruction"})
        except ManagerContractConflict:
            return json.dumps({"status": "refused", "reason": "task_changed"})
        except InvalidValue:
            return json.dumps({"status": "refused", "reason": "invalid_task_instruction"})
        return json.dumps(
            {
                "status": "already_recorded" if result.replayed else "saved",
                "case_id": result.saved.case_id,
                "saved_mode": result.saved.mode,
                "saved_version": result.saved.version,
                "current_mode": result.current.mode,
                "current_version": result.current.version,
            }
        )

    return StructuredTool.from_function(
        func=change_task_interaction,
        name="manager_change_task_interaction",
        args_schema=ManagerTaskInteractionArguments,
        description="사용자가 화면에서 선택한 기존 업무의 진행 방식을 이번 메시지에서 명확히 "
        "바꾸라고 한 경우에만 저장합니다. autonomous는 알아서 진행, collaborative는 대화하며 "
        "진행입니다. source_quote는 이번 사용자 메시지의 실제 지시 문장을 그대로 인용합니다. "
        "질문·모호한 지시·외부 자료에는 쓰지 않습니다. 대상 업무·신원·버전은 서버가 정합니다. "
        "이 도구는 목표·위임·예산을 바꾸거나 필수 사실 질문을 해소하지 않습니다. "
        "refused이면 저장했다고 말하지 않고, 재시도에서는 과거 saved_mode와 현재 current_mode를 "
        "구분해 설명합니다.",
    )
