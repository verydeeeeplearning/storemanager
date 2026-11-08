"""The model supplies answer text; the runtime owns source/run/call authority."""

import json

from langchain.tools import ToolRuntime
from langchain_core.tools import BaseTool, StructuredTool

from src.domain.entities.redacted_summary import MAX_SUMMARY_BYTES
from src.domain.entities.store_workflow import WorkflowConflict
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerAgentMessagesPort, RunContext
from src.domain.services.checkpoint_safety import mask_identity_in_model_text
from src.infrastructure.agents.context import StoreOsContext, resolve_store_id
from src.infrastructure.agents.tools.manager_margin_grounding import (
    MARGIN_CLAIMS_DESCRIPTION,
    MarginClaimArgument,
    withheld_margin_response,
)


def withheld_answer_length_response(text: str) -> str | None:
    if len(mask_identity_in_model_text(text).strip().encode("utf-8")) <= MAX_SUMMARY_BYTES:
        return None
    return json.dumps(
        {
            "status": "answer_too_long",
            "max_utf8_bytes": MAX_SUMMARY_BYTES,
            "message": "답변을 저장하지 않았습니다. 핵심 사실과 미확인 범위를 유지하며 "
            "한국어 약 650자 이내로 줄여 다시 제출하세요.",
        },
        ensure_ascii=False,
    )


def build_manager_answer_tool(
    messages: ManagerAgentMessagesPort, *, context: RunContext
) -> BaseTool:
    def manager_answer(
        text: str,
        runtime: ToolRuntime[StoreOsContext],
        margin_claims: list[MarginClaimArgument] | None = None,
    ) -> str:
        call_id = runtime.tool_call_id
        if not isinstance(call_id, str) or not call_id.strip() or len(call_id) > 200:
            raise InvalidValue("manager answer requires its injected runtime call identity")
        if resolve_store_id(runtime).value != context.identity.store_id:
            raise PermissionDenied("answer runtime differs from the bound manager store")
        too_long = withheld_answer_length_response(text)
        if too_long is not None:
            return too_long
        withheld = withheld_margin_response(runtime.state, text, margin_claims, context=context)
        if withheld is not None:
            return withheld
        try:
            result_id = messages.publish_answer(context, text, call_id)
        except WorkflowConflict:
            return json.dumps(
                {
                    "status": "workflow_not_executed",
                    "next_step": "manager_workflow의 execute를 먼저 호출하고 "
                    "저장된 결과로 답하세요.",
                },
                ensure_ascii=False,
            )
        return json.dumps({"status": "published", "result_message_id": result_id})

    return StructuredTool.from_function(
        func=manager_answer,
        name="manager_answer",
        description="현재 대화에 근거를 확인한 한국어 답변을 저장합니다. "
        "다른 도구의 결과를 확인한 뒤 이 도구만 단독으로 호출합니다. "
        "업무 초안을 접수·실행했다고 단정하지 않습니다. "
        f"본문은 UTF-8 {MAX_SUMMARY_BYTES}바이트(한국어 약 650자) 이내로 설명하며 "
        "식별번호를 넣지 않습니다." + MARGIN_CLAIMS_DESCRIPTION,
    )
