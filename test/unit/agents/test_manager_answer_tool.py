"""Answer authority comes from injected ToolRuntime rather than model arguments."""

import json
from types import SimpleNamespace

import pytest
from langchain.agents import create_agent
from langchain.tools import ToolRuntime
from src.domain.agents.value_objects.ids import StoreId
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.tools.manager_answer import build_manager_answer_tool
from src.infrastructure.agents.tools.manager_operational_answer import (
    build_manager_operational_answer_tool,
)

from test.builders import make_run_context
from test.support.models import ScriptedChatModel, final_message, tool_call_message


def test_actual_agent_injects_call_id_and_schema_has_answer_text_and_optional_margin_claims():
    context = make_run_context(capability="mgr01", store_id="store-001")
    published = []
    answer = build_manager_answer_tool(
        SimpleNamespace(
            publish_answer=lambda ctx, text, call_id: (
                published.append((ctx, text, call_id)) or "result-id"
            )
        ),
        context=context,
    )
    schema = answer.tool_call_schema.model_json_schema()
    assert set(schema["properties"]) == {"text", "margin_claims"}
    assert schema["required"] == ["text"]
    model = ScriptedChatModel(
        responses=[
            tool_call_message(
                "manager_answer", {"text": "매장을 확인했습니다."}, "runtime-call-one"
            ),
            final_message("저장했습니다."),
        ],
        calls=[],
    )
    create_agent(model=model, tools=[answer], context_schema=StoreOsContext).invoke(
        {"messages": [{"role": "user", "content": "현재 매장을 확인해 주세요."}]},
        context=StoreOsContext(StoreId("store-001")),
    )
    assert published == [(context, "매장을 확인했습니다.", "runtime-call-one")]


@pytest.mark.parametrize("call_id", [None, "", " ", "x" * 201])
def test_unbound_call_identity_cannot_publish(call_id):
    context = make_run_context(capability="mgr01", store_id="store-001")
    answer = build_manager_answer_tool(SimpleNamespace(), context=context)
    runtime = ToolRuntime(
        state={},
        context=StoreOsContext(StoreId("store-001")),
        config={},
        stream_writer=lambda _value: None,
        tool_call_id=call_id,
        store=None,
    )
    with pytest.raises(InvalidValue):
        answer.func(text="확인했습니다.", runtime=runtime)


def test_a_tool_cannot_publish_under_another_runtime_store():
    context = make_run_context(capability="mgr01", store_id="store-001")
    answer = build_manager_answer_tool(SimpleNamespace(), context=context)
    runtime = ToolRuntime(
        state={},
        context=StoreOsContext(StoreId("store-002")),
        config={},
        stream_writer=lambda _value: None,
        tool_call_id="call-one",
        store=None,
    )
    with pytest.raises(PermissionDenied):
        answer.func(text="확인했습니다.", runtime=runtime)


@pytest.mark.parametrize("operational", [False, True])
@pytest.mark.parametrize("oversized", ["가" * 667, "a" * 2001], ids=["utf8", "ascii"])
def test_an_oversized_answer_is_repaired_by_the_agent_before_any_publication(
    operational, oversized
):
    context = make_run_context(capability="mgr01", store_id="store-001")
    published = []

    def publish(ctx, text, call_id):
        published.append((ctx, text, call_id))
        return "result-id"

    answer = (
        build_manager_operational_answer_tool(
            SimpleNamespace(publish_final=publish), context=context
        )
        if operational
        else build_manager_answer_tool(SimpleNamespace(publish_answer=publish), context=context)
    )
    model = ScriptedChatModel(
        responses=[
            tool_call_message("manager_answer", {"text": oversized}, "too-long"),
            tool_call_message(
                "manager_answer", {"text": "최신 회신은 일부 시간만 가능합니다."}, "shortened"
            ),
            final_message("저장했습니다."),
        ],
        calls=[],
    )
    result = create_agent(model=model, tools=[answer], context_schema=StoreOsContext).invoke(
        {"messages": [{"role": "user", "content": "최신 회신을 알려주세요."}]},
        context=StoreOsContext(StoreId("store-001")),
    )
    receipts = [
        json.loads(message.content) for message in result["messages"] if message.type == "tool"
    ]
    assert receipts[0]["status"] == "answer_too_long"
    assert receipts[0]["max_utf8_bytes"] == 2000
    assert receipts[1]["status"] == ("recorded" if operational else "published")
    assert published == [(context, "최신 회신은 일부 시간만 가능합니다.", "shortened")]
