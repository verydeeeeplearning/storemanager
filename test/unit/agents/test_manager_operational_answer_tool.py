from types import SimpleNamespace

from langchain.agents import create_agent
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.tools.manager_operational_answer import (
    build_manager_operational_answer_tool,
)

from test.builders import make_run_context
from test.support.models import ScriptedChatModel, final_message, tool_call_message


def test_operational_answer_uses_retained_output_instead_of_a_conversation_message():
    context = make_run_context(capability="mgr01", store_id="store-001")
    calls = []
    tool = build_manager_operational_answer_tool(
        SimpleNamespace(
            publish_final=lambda ctx, text, key: calls.append((ctx, text, key)) or "output-ref"
        ),
        context=context,
    )
    schema = tool.tool_call_schema.model_json_schema()
    assert set(schema["properties"]) == {"text", "margin_claims"}
    assert schema["required"] == ["text"]
    model = ScriptedChatModel(
        responses=[
            tool_call_message("manager_answer", {"text": "자료가 부족합니다."}, "op-call"),
            final_message("기록했습니다"),
        ],
        calls=[],
    )
    create_agent(model=model, tools=[tool], context_schema=StoreOsContext).invoke(
        {"messages": [{"role": "system", "content": "실제 원천 사건입니다."}]},
        context=StoreOsContext(StoreId("store-001")),
    )
    assert calls == [(context, "자료가 부족합니다.", "op-call")]
