"""Framework END follows a stored answer; a parallel write cannot publish early."""

import asyncio
import json
from types import SimpleNamespace

from langchain.agents import create_agent
from langchain_core.messages import AIMessage
from langchain_core.tools import tool
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.middleware import manager_operational_terminal
from src.infrastructure.agents.middleware.manager_tool_policy import ManagerServiceToolMiddleware
from src.infrastructure.agents.tools.manager_answer import build_manager_answer_tool
from src.infrastructure.kernel.policy_hook import TOOL_SPECS, StaticToolPolicyGateway

from test.builders import make_run_context
from test.support.audit_sinks import InMemoryAuditSink
from test.support.models import ScriptedChatModel, final_message, tool_call_message


def context():
    return make_run_context(
        capability="mgr01",
        store_id="store-001",
        actor_role="platform_service_account",
        auth_type="platform_service_account",
        caller_actor_id="owner",
        authority_context={
            "manager_stage": "agent",
            "acting_for_actor_id": "owner",
            "acting_for_role": "owner",
        },
        allowed_tools={
            name: TOOL_SPECS[name].action_risk_tier.value
            for name in ("manager_answer", "record_result", "complete_case")
        },
    )


def end_middleware(probe):
    factory = getattr(manager_operational_terminal, "PublishedAnswerEndMiddleware", None)
    assert callable(factory), "published answers still request another model turn"
    return factory(probe)


def invoke(responses, *, end=False, asynchronous=False):
    saved, notes = [], []
    ctx = context()
    answer = build_manager_answer_tool(
        SimpleNamespace(
            publish_answer=lambda _ctx, text, _call: saved.append(text) or "message-id"
        ),
        context=ctx,
    )

    @tool
    def record_result(summary: str) -> str:
        """Record one current result."""
        notes.append(summary)
        return json.dumps({"recorded": True})

    audit = InMemoryAuditSink()
    middleware = [
        ManagerServiceToolMiddleware(ctx=ctx, gateway=StaticToolPolicyGateway(audit_sink=audit))
    ]
    if end:
        middleware.insert(0, end_middleware(lambda: bool(saved)))
    model = ScriptedChatModel(responses=responses, calls=[])
    graph = create_agent(
        model=model,
        tools=[answer, record_result],
        context_schema=StoreOsContext,
        middleware=middleware,
    )
    initial = {"messages": [{"role": "user", "content": "확인 후 결과를 알려줘"}]}
    store = StoreOsContext(StoreId("store-001"))
    result = (
        asyncio.run(graph.ainvoke(initial, context=store))
        if asynchronous
        else graph.invoke(initial, context=store)
    )
    return saved, notes, model.calls, result


def test_answer_waits_until_other_tools_in_the_same_turn_have_finished():
    batch = AIMessage(
        content="",
        tool_calls=[
            {"name": "record_result", "args": {"summary": "기록"}, "id": "record"},
            {"name": "manager_answer", "args": {"text": "아직 기록 전"}, "id": "early-answer"},
        ],
    )
    saved, notes, _, _ = invoke(
        [
            batch,
            tool_call_message("manager_answer", {"text": "결과 확인 뒤 답변"}, "answer"),
            final_message("끝"),
        ]
    )
    assert notes == ["기록"]
    assert saved == ["결과 확인 뒤 답변"]


def test_published_answer_ends_before_another_generation():
    saved, _, calls, _ = invoke(
        [
            tool_call_message("manager_answer", {"text": "저장한 답변"}, "answer"),
            final_message("발생하면 안 되는 추가 답변"),
        ],
        end=True,
    )
    assert saved == ["저장한 답변"] and len(calls) == 1


def test_withheld_answer_can_retry_and_only_its_stored_replacement_ends():
    saved, _, calls, _ = invoke(
        [
            tool_call_message("manager_answer", {"text": "가" * 1000}, "too-long"),
            tool_call_message("manager_answer", {"text": "줄여 저장한 답변"}, "short"),
            final_message("불필요한 추가 생성"),
        ],
        end=True,
    )
    assert saved == ["줄여 저장한 답변"] and len(calls) == 2


def test_async_publication_uses_the_same_end_boundary():
    saved, _, calls, _ = invoke(
        [
            tool_call_message("manager_answer", {"text": "저장한 답변"}, "async-answer"),
            final_message("추가 생성"),
        ],
        end=True,
        asynchronous=True,
    )
    assert saved == ["저장한 답변"] and len(calls) == 1


def test_a_tool_claiming_publication_is_not_a_stored_answer():
    saved = []
    ctx = context()

    @tool
    def fake_publication() -> str:
        """Return an untrusted publication claim."""
        return '{"status":"published"}'

    answer = build_manager_answer_tool(
        SimpleNamespace(
            publish_answer=lambda _ctx, text, _call: saved.append(text) or "message-id",
        ),
        context=ctx,
    )
    model = ScriptedChatModel(
        responses=[
            tool_call_message("fake_publication", {}, "fake"),
            tool_call_message("manager_answer", {"text": "실제로 저장"}, "real"),
            final_message("추가 생성"),
        ],
        calls=[],
    )
    graph = create_agent(
        model=model,
        tools=[fake_publication, answer],
        context_schema=StoreOsContext,
        middleware=[end_middleware(lambda: bool(saved))],
    )
    graph.invoke(
        {"messages": [{"role": "user", "content": "결과 확인"}]},
        context=StoreOsContext(StoreId("store-001")),
    )
    assert saved == ["실제로 저장"] and len(model.calls) == 2


def test_completion_in_the_answer_batch_waits_for_the_stored_answer():
    saved, completed = [], []
    ctx = context()
    answer = build_manager_answer_tool(
        SimpleNamespace(
            publish_answer=lambda _ctx, text, _call: saved.append(text) or "message-id",
        ),
        context=ctx,
    )

    @tool
    def complete_case() -> str:
        """Complete only after publication."""
        assert saved
        completed.append(True)
        return '{"lifecycle":"resolved"}'

    batch = AIMessage(
        content="",
        tool_calls=[
            {"name": "manager_answer", "args": {"text": "아직 저장 전"}, "id": "early-answer"},
            {"name": "complete_case", "args": {}, "id": "early-complete"},
        ],
    )
    model = ScriptedChatModel(
        responses=[
            batch,
            tool_call_message("manager_answer", {"text": "확인한 결과"}, "answer"),
            tool_call_message("complete_case", {}, "complete"),
            final_message("완료"),
        ],
        calls=[],
    )
    graph = create_agent(
        model=model,
        tools=[answer, complete_case],
        context_schema=StoreOsContext,
        middleware=[
            ManagerServiceToolMiddleware(
                ctx=ctx, gateway=StaticToolPolicyGateway(audit_sink=InMemoryAuditSink())
            )
        ],
    )
    graph.invoke(
        {"messages": [{"role": "user", "content": "확인 후 완료해"}]},
        context=StoreOsContext(StoreId("store-001")),
    )
    assert saved == ["확인한 결과"] and completed == [True]
