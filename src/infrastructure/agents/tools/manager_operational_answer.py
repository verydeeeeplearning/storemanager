"""Native operational output has a real Case/source, without a synthetic human message."""

import json

from langchain.tools import ToolRuntime
from langchain_core.tools import BaseTool, StructuredTool

from src.domain.entities.redacted_summary import MAX_SUMMARY_BYTES
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import ManagerAgentOperationalOutputPort, RunContext
from src.infrastructure.agents.context import StoreOsContext, resolve_store_id
from src.infrastructure.agents.tools.manager_answer import withheld_answer_length_response
from src.infrastructure.agents.tools.manager_margin_grounding import (
    MARGIN_CLAIMS_DESCRIPTION,
    MarginClaimArgument,
    withheld_margin_response,
)


def build_manager_operational_answer_tool(
    output: ManagerAgentOperationalOutputPort, *, context: RunContext
) -> BaseTool:
    def manager_answer(
        text: str,
        runtime: ToolRuntime[StoreOsContext],
        margin_claims: list[MarginClaimArgument] | None = None,
    ) -> str:
        call_id = runtime.tool_call_id
        if not isinstance(call_id, str) or not call_id.strip() or len(call_id) > 200:
            raise InvalidValue("operational answer needs its injected call identity")
        if resolve_store_id(runtime).value != context.identity.store_id:
            raise PermissionDenied("operational output store differs from its frozen run")
        too_long = withheld_answer_length_response(text)
        if too_long is not None:
            return too_long
        withheld = withheld_margin_response(runtime.state, text, margin_claims)
        if withheld is not None:
            return withheld
        return json.dumps(
            {"status": "recorded", "result_ref": output.publish_final(context, text, call_id)}
        )

    return StructuredTool.from_function(
        func=manager_answer,
        name="manager_answer",
        description="현재 접수 업무나 실제 원천 사건의 확인 결과를 비공개로 저장합니다. "
        "결과 기록·예약 등 다른 도구의 저장 결과를 확인한 뒤 이 도구만 단독으로 호출합니다. "
        f"본문은 UTF-8 {MAX_SUMMARY_BYTES}바이트(한국어 약 650자) 이내입니다. "
        "이 기록만으로 업무 완료·외부 발송을 주장하지 않습니다." + MARGIN_CLAIMS_DESCRIPTION,
    )
