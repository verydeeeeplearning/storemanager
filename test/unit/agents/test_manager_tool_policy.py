"""Native manager services must execute under the existing frozen tool policy boundary."""

import asyncio
from dataclasses import replace
from types import SimpleNamespace

import pytest
from langchain.agents import create_agent
from langchain.agents.middleware.types import ToolCallRequest
from langchain.tools import ToolRuntime
from langchain_core.messages import ToolMessage
from langchain_core.tools import StructuredTool
from src.domain.agents.value_objects.ids import StoreId
from src.domain.errors import PermissionDenied
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.middleware.manager_tool_policy import ManagerServiceToolMiddleware
from src.infrastructure.agents.tools.manager_answer import build_manager_answer_tool
from src.infrastructure.kernel.policy_hook import TOOL_SPECS, StaticToolPolicyGateway

from test.builders import make_run_context
from test.support.audit_sinks import InMemoryAuditSink
from test.support.models import ScriptedChatModel, final_message, tool_call_message


def setup(name="manager_answer", *, allowed=True, quota=None):
    spec = TOOL_SPECS[name]
    ctx = make_run_context(
        capability="mgr01",
        store_id="store-001",
        auth_type="platform_service_account",
        actor_role="platform_service_account",
        caller_actor_id="human-owner",
        authority_context={
            "manager_stage": "agent",
            "acting_for_actor_id": "human-owner",
            "acting_for_role": "owner",
        },
        allowed_tools={name: spec.action_risk_tier.value} if allowed else {},
    )
    if quota is not None:
        ctx = replace(ctx, policy=replace(ctx.policy, autonomy_limits={"max_tool_calls": 2}))
    sink = InMemoryAuditSink()
    gateway = StaticToolPolicyGateway(audit_sink=sink, quota=quota)
    return ctx, gateway, sink, ManagerServiceToolMiddleware(ctx=ctx, gateway=gateway)


def request(name="manager_answer", arguments=None):
    runtime = ToolRuntime(
        state={},
        context=StoreOsContext(StoreId("store-001")),
        config={},
        stream_writer=lambda _value: None,
        tool_call_id="runtime-call-one",
        store=None,
    )
    return ToolCallRequest(
        tool_call={
            "name": name,
            "args": {"text": "PRIVATE request body"} if arguments is None else arguments,
            "id": "runtime-call-one",
            "type": "tool_call",
        },
        tool=StructuredTool.from_function(
            func=lambda **_arguments: "unused",
            name=name,
            description="test tool",
            args_schema={"type": "object", "properties": {}},
        ),
        state={},
        runtime=runtime,
    )


def test_policy_allows_actual_handler_and_audits_hash_refs_without_private_body():
    ctx, gateway, sink, middleware = setup()
    received = []
    actual = ToolMessage(content="PRIVATE result body", tool_call_id="runtime-call-one")

    def handler(call):
        received.append(call)
        return actual

    assert middleware.wrap_tool_call(request(), handler) is actual
    assert len(received) == 1 and received[0].tool_call["args"] == {"text": "PRIVATE request body"}
    assert {entry["event"] for entry in gateway.audit} == {"authorize", "record_result"}
    assert all(entry["run_id"] == ctx.identity.run_id for entry in sink.entries)
    assert "PRIVATE" not in str(sink.entries)
    assert gateway.audit[-1]["result_ref"].startswith("ref:manager-service-tool-result:")


@pytest.mark.parametrize(
    "arguments",
    [
        {"text": "body", "store_id": "other"},
        {"text": "body", "actor_id": "other"},
        {"text": "body", "policy_version": "forged"},
        {"text": 42},
    ],
)
def test_model_authority_fields_or_schema_changes_cannot_reach_handler(arguments):
    _, _, _, middleware = setup()
    with pytest.raises(PermissionDenied):
        middleware.wrap_tool_call(
            request(arguments=arguments), lambda _request: pytest.fail("denied handler executed")
        )


def test_denied_allowlist_and_quota_execute_no_handler():
    for _, _, _, middleware in (
        setup(allowed=False),
        setup(quota=SimpleNamespace(admit=lambda *_args, **_kwargs: False)),
    ):
        with pytest.raises(PermissionDenied):
            middleware.wrap_tool_call(
                request(), lambda _request: pytest.fail("denied handler executed")
            )


def test_optional_null_goal_is_omitted_before_canonical_schema_and_actual_handler():
    _, gateway, _, middleware = setup(name="manager_propose_intents")
    received = []
    middleware.wrap_tool_call(
        request("manager_propose_intents", {"items": [], "goal_title": None}),
        lambda call: (
            received.append(call.tool_call["args"])
            or ToolMessage("ok", tool_call_id="runtime-call-one")
        ),
    )
    assert received == [{"items": []}] and gateway.audit[-1]["success"] == "True"


@pytest.mark.parametrize("quantity", [None, "3"])
def test_partial_inventory_quantity_reaches_the_same_policy_handler(quantity):
    name = "manager_reallocate_pending_stock"
    _, gateway, _, middleware = setup(name=name)
    arguments = {
        "source_allocation_id": "source",
        "target_demand_id": "target",
        "expected_pending_quantity": "5",
        "transfer_quantity": quantity,
    }
    received = []
    middleware.wrap_tool_call(
        request(name, arguments),
        lambda call: (
            received.append(call.tool_call["args"])
            or ToolMessage("ok", tool_call_id="runtime-call-one")
        ),
    )
    expected = {k: v for k, v in arguments.items() if v is not None}
    assert received == [expected] and gateway.audit[-1]["success"] == "True"


def test_existing_read_tool_boundary_is_not_admitted_or_audited_twice():
    _, gateway, _, middleware = setup()
    actual = ToolMessage("ok", tool_call_id="runtime-call-one")
    assert (
        middleware.wrap_tool_call(request("manager_margin_evidence", {}), lambda _request: actual)
        is actual
    )
    assert gateway.audit == []


def test_async_handler_runs_on_its_original_loop_and_uses_the_same_executor_audit():
    _, gateway, _, middleware = setup()
    actual = ToolMessage("PRIVATE async body", tool_call_id="runtime-call-one")

    async def call():
        loop = asyncio.get_running_loop()

        async def handler(_request):
            assert asyncio.get_running_loop() is loop
            return actual

        return await middleware.awrap_tool_call(request(), handler)

    assert asyncio.run(call()) is actual
    assert [entry["event"] for entry in gateway.audit] == ["authorize", "record_result"]
    assert "PRIVATE" not in str(gateway.audit)


def test_handler_error_is_recorded_once_without_private_exception_text():
    _, gateway, sink, middleware = setup()

    def handler(_request):
        raise RuntimeError("PRIVATE source in error")

    with pytest.raises(RuntimeError, match="PRIVATE source"):
        middleware.wrap_tool_call(request(), handler)
    result_events = [entry for entry in sink.entries if entry["event"] == "record_result"]
    assert len(result_events) == 1 and result_events[0]["success"] == "False"
    assert result_events[0]["error_digest"] and "PRIVATE" not in str(sink.entries)


def test_runtime_store_and_call_identity_are_not_model_selectable():
    _, gateway, _, middleware = setup()
    call = request()
    changed = call.override(tool_call={**call.tool_call, "id": "another-call"})
    with pytest.raises(PermissionDenied):
        middleware.wrap_tool_call(changed, lambda _request: pytest.fail("forged call executed"))
    call.runtime.context = StoreOsContext(StoreId("store-002"))
    with pytest.raises(PermissionDenied):
        middleware.wrap_tool_call(call, lambda _request: pytest.fail("other store executed"))
    assert gateway.audit == []


def test_a_read_only_child_cannot_authorize_a_service_name_it_does_not_have():
    _, gateway, _, middleware = setup(name="memory_write")
    child_request = request("memory_write", {"category": "store_fact", "text": "text"}).override(
        tool=None
    )
    with pytest.raises(PermissionDenied, match="not installed"):
        middleware.wrap_tool_call(
            child_request, lambda _request: pytest.fail("child write executed")
        )
    assert gateway.audit == []


@pytest.mark.parametrize(
    "name,arguments",
    [
        ("manager_answer", {"text": "PRIVATE answer"}),
        ("manager_propose_intents", {"items": []}),
        ("memory_query", {}),
        ("memory_write", {"category": "store_fact", "text": "PRIVATE memory"}),
        (
            "memory_edit",
            {
                "memory_id": "memory-id",
                "category": "store_fact",
                "text": "PRIVATE edit",
                "expected_version": 1,
            },
        ),
        ("memory_forget", {"memory_id": "memory-id", "expected_version": 1}),
    ],
)
def test_each_native_service_executes_and_consumes_one_policy_quota_admission(name, arguments):
    admitted = []
    quota = SimpleNamespace(admit=lambda call, **_kwargs: admitted.append(call.tool_name) or True)
    _, gateway, _, middleware = setup(name=name, quota=quota)
    result = ToolMessage("PRIVATE result", tool_call_id="runtime-call-one")
    assert middleware.wrap_tool_call(request(name, arguments), lambda _request: result) is result
    assert admitted == [name] and len(gateway.audit) == 2


@pytest.mark.parametrize("asynchronous", [False, True])
def test_real_agent_runtime_keeps_the_native_answer_handler_and_policy_boundary(asynchronous):
    ctx, gateway, sink, middleware = setup()
    saved = []
    answer = build_manager_answer_tool(
        SimpleNamespace(
            publish_answer=lambda context, text, call_id: (
                saved.append((context, text, call_id)) or "result-id"
            )
        ),
        context=ctx,
    )
    model = ScriptedChatModel(
        responses=[
            tool_call_message(
                "manager_answer", {"text": "PRIVATE native answer"}, "runtime-call-one"
            ),
            final_message("저장했습니다."),
        ],
        calls=[],
    )
    graph = create_agent(
        model=model, tools=[answer], middleware=[middleware], context_schema=StoreOsContext
    )
    initial = {"messages": [{"role": "user", "content": "확인해 주세요."}]}
    context = StoreOsContext(StoreId("store-001"))
    if asynchronous:
        result = asyncio.run(graph.ainvoke(initial, context=context))
    else:
        result = graph.invoke(initial, context=context)
    assert saved == [(ctx, "PRIVATE native answer", "runtime-call-one")]
    assert result["messages"][-1].text == "저장했습니다."
    assert [entry["event"] for entry in gateway.audit] == ["authorize", "record_result"]
    assert "PRIVATE" not in str(sink.entries)


class ToolTrace:
    def __init__(self):
        self.events = []

    def record_guarded(self, ctx, event, key, **metadata):
        self.events.append((event, key, metadata))

    def record_many_guarded(self, ctx, specs):
        for event, key, metadata in specs:
            self.record_guarded(ctx, event, key, **metadata)


@pytest.mark.parametrize("asynchronous", [False, True])
@pytest.mark.security
def test_native_answer_trace_uses_the_real_agent_tool_boundary_without_private_text(asynchronous):
    ctx, gateway, _, _ = setup()
    trace, saved = ToolTrace(), []
    middleware = ManagerServiceToolMiddleware(ctx=ctx, gateway=gateway, tracer=trace)
    answer = build_manager_answer_tool(
        SimpleNamespace(publish_answer=lambda *_args: saved.append("saved") or "PRIVATE result"),
        context=ctx,
    )
    graph = create_agent(
        model=ScriptedChatModel(
            responses=[
                tool_call_message("manager_answer", {"text": "PRIVATE answer"}, "trace-call"),
                final_message("저장했습니다."),
            ],
            calls=[],
        ),
        tools=[answer],
        middleware=[middleware],
        context_schema=StoreOsContext,
    )
    initial = {"messages": [{"role": "user", "content": "PRIVATE request"}]}
    runtime_context = StoreOsContext(StoreId("store-001"))
    if asynchronous:
        asyncio.run(graph.ainvoke(initial, context=runtime_context))
    else:
        graph.invoke(initial, context=runtime_context)
    assert saved == ["saved"]
    assert [event for event, _, _ in trace.events] == ["tool.call"]
    assert trace.events[0][1] == "tool:trace-call:call"
    assert trace.events[0][2]["payload_ref"].startswith("tool-result:sha256:")
    assert "PRIVATE" not in str(trace.events) and ctx.identity.caller_actor_id not in str(
        trace.events
    )
    assert [entry["event"] for entry in gateway.audit] == ["authorize", "record_result"]


@pytest.mark.security
def test_native_policy_denial_is_a_block_without_a_tool_call_or_effect():
    ctx, gateway, _, _ = setup(allowed=False)
    trace = ToolTrace()
    middleware = ManagerServiceToolMiddleware(ctx=ctx, gateway=gateway, tracer=trace)
    with pytest.raises(PermissionDenied):
        middleware.wrap_tool_call(request(), lambda _request: pytest.fail("denied tool executed"))
    assert [event for event, _, _ in trace.events] == ["guardrail.block"]


@pytest.mark.parametrize("raised", [False, True])
@pytest.mark.security
def test_native_tool_failure_is_traced_and_preserves_the_original_outcome(raised):
    ctx, gateway, _, _ = setup()
    trace = ToolTrace()
    middleware = ManagerServiceToolMiddleware(ctx=ctx, gateway=gateway, tracer=trace)
    original = ToolMessage("PRIVATE failure", tool_call_id="runtime-call-one", status="error")

    def handler(_request):
        if raised:
            raise RuntimeError("PRIVATE failure")
        return original

    if raised:
        with pytest.raises(RuntimeError, match="PRIVATE failure"):
            middleware.wrap_tool_call(request(), handler)
    else:
        assert middleware.wrap_tool_call(request(), handler) is original
    assert [event for event, _, _ in trace.events] == ["tool.call", "guardrail.block"]
    assert "PRIVATE" not in str(trace.events)
