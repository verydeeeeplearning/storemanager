"""Answer authority comes from injected ToolRuntime rather than model arguments."""

from types import SimpleNamespace

import pytest
from langchain.agents import create_agent
from langchain.tools import ToolRuntime
from src.domain.agents.value_objects.ids import StoreId
from src.domain.errors import InvalidValue, PermissionDenied
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.tools.manager_answer import build_manager_answer_tool

from test.builders import make_run_context
from test.support.models import ScriptedChatModel, final_message, tool_call_message


def test_actual_agent_injects_call_id_and_schema_has_only_answer_text():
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
    assert set(answer.tool_call_schema.model_json_schema()["properties"]) == {"text"}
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
