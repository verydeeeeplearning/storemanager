"""The model supplies answer text; the runtime owns source/run/call authority."""

import json

from langchain.tools import ToolRuntime
from langchain_core.tools import BaseTool, StructuredTool

from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerAgentMessagesPort, RunContext
from src.infrastructure.agents.context import StoreOsContext, resolve_store_id


def build_manager_answer_tool(
    messages: ManagerAgentMessagesPort, *, context: RunContext
) -> BaseTool:
    def manager_answer(text: str, runtime: ToolRuntime[StoreOsContext]) -> str:
        call_id = runtime.tool_call_id
        if not isinstance(call_id, str) or not call_id.strip() or len(call_id) > 200:
            raise InvalidValue("manager answer requires its injected runtime call identity")
        if resolve_store_id(runtime).value != context.identity.store_id:
            raise PermissionDenied("answer runtime differs from the bound manager store")
        result_id = messages.publish_answer(context, text, call_id)
        return json.dumps({"status": "published", "result_message_id": result_id})

    return StructuredTool.from_function(
        func=manager_answer,
        name="manager_answer",
        description="현재 대화에 근거를 확인한 한국어 답변을 저장합니다. "
        "업무 초안을 접수·실행했다고 단정하지 않습니다. "
        "본문은 짧게 설명하며 식별번호를 넣지 않습니다.",
    )
