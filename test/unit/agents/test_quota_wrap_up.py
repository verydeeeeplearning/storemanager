"""한도에 걸린 도구 호출은 run 실패 대신 마무리 안내로 돌려준다 (PLAN71 R1 유예 결함).

R-1 실행에서 사례 A(조회가 많은 질문)가 `max_tool_calls: 8`을 조회로 다 쓰면, 다음 조회가
`tool_quota_exceeded`로 거부되고 그 예외가 run 전체를 끝냈다. 답변 도구 몫
(`RESERVED_ANSWER_CALLS`)은 남아 있었지만 모델이 그 몫을 쓸 기회를 얻지 못했다. 한도는 그대로 두고,
한도 거부만 모델에게 돌려주어 남은 몫으로 답하게 한다.

- 한도 거부만 대상이다. 허용 목록·인자 검증·권한 거부는 이전과 똑같이 run을 멈춘다.
- 안내는 정해진 횟수까지만 준다. 모델이 안내를 무시하고 계속 호출하면 이전처럼 멈춘다.
- 거부 감사 기록과 trace는 그대로 남는다. 안내는 도구를 실행하지 않는다.
- 안내를 설정하지 않은 호출자(기본값)는 이전과 똑같다.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest
from langchain.agents import create_agent
from langchain.agents.middleware.types import ToolCallRequest
from langchain.tools import ToolRuntime
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import StructuredTool
from src.domain.agents.value_objects.ids import StoreId
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import ToolPolicyDenied
from src.domain.interfaces.ports.tool_execution import TOOL_DENY_REASON_CODES
from src.domain.services.manager_workload_catalog import MANAGER_TOOL_NAMES
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.middleware.manager_tool_policy import ManagerServiceToolMiddleware
from src.infrastructure.agents.quota_wrap_up import (
    MAX_WRAP_UP_TURNS,
    QuotaWrapUp,
    quota_turn_key,
)
from src.infrastructure.agents.tools.manager_answer import build_manager_answer_tool
from src.infrastructure.agents.tools.manager_reads import ManagerReadToolAdapter
from src.infrastructure.kernel.policy_hook import (
    RESERVED_ANSWER_CALLS,
    TOOL_SPECS,
    StaticToolPolicyGateway,
)

from test.builders import make_run_context
from test.support.audit_sinks import InMemoryAuditSink
from test.support.models import ScriptedChatModel, final_message

QUOTA = "tool_quota_exceeded"
READ = "manager_margin_evidence"
TENANT = "11111111-1111-4111-8111-111111111111"
OWNER = "22222222-2222-4222-8222-222222222222"
SERVICE = "33333333-3333-4333-8333-333333333333"
STORE = "44444444-4444-4444-8444-444444444444"


class CountingQuota:
    """실제 집행기와 같은 뜻으로 센다. 지금까지 받은 건수가 한도 이상이면 거절한다."""

    def __init__(self) -> None:
        self.admitted = 0

    def admit(self, call: Any, *, per_run_limit: int, tenant_daily_limit: int) -> bool:
        if per_run_limit and self.admitted >= per_run_limit:
            return False
        self.admitted += 1
        return True


class ToolTrace:
    def __init__(self) -> None:
        self.events: list[tuple[str, str]] = []

    def record_guarded(self, ctx: Any, event: str, key: str, **metadata: Any) -> None:
        self.events.append((event, key))

    def record_many_guarded(self, ctx: Any, specs: Any) -> None:
        for event, key, metadata in specs:
            self.record_guarded(ctx, event, key, **metadata)


# ---------------------------------------------------------------- 안내 규칙 자체


def test_only_a_quota_denial_gets_a_wrap_up_notice():
    wrap_up = QuotaWrapUp()
    notice = wrap_up.notice(QUOTA, "turn-1", tool_name=READ)
    assert notice is not None
    body = json.loads(notice)
    assert body["status"] == QUOTA and "manager_answer" in body["instruction"]
    others = sorted(TOOL_DENY_REASON_CODES - {QUOTA})
    assert others, "닫힌 사유 어휘에 한도 말고 다른 사유가 있어야 이 대조가 의미가 있다"
    assert [
        code for code in others if QuotaWrapUp().notice(code, "turn-1", tool_name=READ) is not None
    ] == []


def test_a_denied_answer_tool_is_told_to_finish_in_plain_words_not_to_call_itself_again():
    wrap_up = QuotaWrapUp()
    after_read = json.loads(wrap_up.notice(QUOTA, "turn-1", tool_name=READ))
    after_answer = json.loads(wrap_up.notice(QUOTA, "turn-2", tool_name="manager_answer"))
    assert "manager_answer" in after_read["instruction"]
    assert "manager_answer" not in after_answer["instruction"]
    assert after_answer["status"] == QUOTA


def test_the_notice_is_bounded_by_distinct_model_turns():
    wrap_up = QuotaWrapUp()
    turns = [f"turn-{index}" for index in range(MAX_WRAP_UP_TURNS)]
    assert all(wrap_up.notice(QUOTA, turn, tool_name=READ) is not None for turn in turns)
    assert wrap_up.notice(QUOTA, f"turn-{MAX_WRAP_UP_TURNS}", tool_name=READ) is None


def test_parallel_denials_in_one_model_turn_share_one_notice_slot():
    wrap_up = QuotaWrapUp()
    assert [wrap_up.notice(QUOTA, "turn-1", tool_name=READ) is not None for _ in range(5)] == [
        True
    ] * 5
    assert wrap_up.notice(QUOTA, "turn-2", tool_name=READ) is not None
    assert wrap_up.notice(QUOTA, "turn-3", tool_name=READ) is None
    # 이미 안내한 턴은 한도에 닿은 뒤에도 같은 안내를 받는다.
    assert wrap_up.notice(QUOTA, "turn-1", tool_name=READ) is not None


def test_the_turn_key_is_the_model_message_that_made_the_call():
    state = {"messages": [AIMessage(content="", id="ai-1"), AIMessage(content="", id="ai-2")]}
    assert quota_turn_key(state, "call-9") == "ai-2"
    assert quota_turn_key({"messages": []}, "call-9") == "call-9"
    assert quota_turn_key({}, "call-9") == "call-9"
    assert quota_turn_key({"messages": [AIMessage(content="")]}, "call-9") == "call-9"


# ---------------------------------------------------------------- 서비스 도구 미들웨어


def service_middleware(
    name: str = "memory_query",
    *,
    allowed: bool = True,
    wrap_up: QuotaWrapUp | None = None,
    limit: int = 1,
    tracer: Any = None,
):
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
        allowed_tools={name: spec.action_risk_tier.value, "manager_answer": "R1"}
        if allowed
        else {},
    )
    ctx = replace(ctx, policy=replace(ctx.policy, autonomy_limits={"max_tool_calls": limit}))
    sink = InMemoryAuditSink()
    gateway = StaticToolPolicyGateway(audit_sink=sink, quota=CountingQuota())
    middleware = ManagerServiceToolMiddleware(
        ctx=ctx, gateway=gateway, tracer=tracer, quota_wrap_up=wrap_up
    )
    return ctx, gateway, middleware


def request(
    name: str = "memory_query",
    arguments: dict[str, Any] | None = None,
    call_id: str = "call-1",
    ai_id: str | None = None,
):
    runtime = ToolRuntime(
        state={"messages": [AIMessage(content="", id=ai_id or f"ai-for-{call_id}")]},
        context=StoreOsContext(StoreId("store-001")),
        config={},
        stream_writer=lambda _value: None,
        tool_call_id=call_id,
        store=None,
    )
    return ToolCallRequest(
        tool_call={"name": name, "args": arguments or {}, "id": call_id, "type": "tool_call"},
        tool=StructuredTool.from_function(
            func=lambda **_arguments: "unused",
            name=name,
            description="test tool",
            args_schema={"type": "object", "properties": {}},
        ),
        state=runtime.state,
        runtime=runtime,
    )


def use_up_the_limit(middleware: ManagerServiceToolMiddleware) -> None:
    ok = ToolMessage("ok", tool_call_id="call-0")
    assert middleware.wrap_tool_call(request(call_id="call-0"), lambda _request: ok) is ok


def test_a_quota_denial_returns_a_wrap_up_notice_instead_of_ending_the_run():
    trace = ToolTrace()
    _, gateway, middleware = service_middleware(wrap_up=QuotaWrapUp(), tracer=trace)
    use_up_the_limit(middleware)
    result = middleware.wrap_tool_call(
        request(call_id="call-1"), lambda _request: pytest.fail("denied handler executed")
    )
    assert isinstance(result, ToolMessage) and result.tool_call_id == "call-1"
    assert result.status == "error" and json.loads(result.content)["status"] == QUOTA
    # 안내는 거부를 지우지 않는다. 감사에 거부가, trace에 차단이 남는다.
    assert gateway.audit[-1]["event"] == "deny" and gateway.audit[-1]["reason_code"] == QUOTA
    assert [event for event, _ in trace.events].count("guardrail.block") == 1


def test_without_a_wrap_up_a_quota_denial_still_ends_the_run():
    _, _, middleware = service_middleware(wrap_up=None)
    use_up_the_limit(middleware)
    with pytest.raises(ToolPolicyDenied) as raised:
        middleware.wrap_tool_call(
            request(call_id="call-1"), lambda _request: pytest.fail("denied handler executed")
        )
    assert raised.value.reason_code == QUOTA


def test_a_model_that_ignores_the_notice_is_stopped_after_the_bound():
    _, _, middleware = service_middleware(wrap_up=QuotaWrapUp())
    use_up_the_limit(middleware)
    for index in range(MAX_WRAP_UP_TURNS):
        result = middleware.wrap_tool_call(
            request(call_id=f"over-{index}"), lambda _request: pytest.fail("executed")
        )
        assert json.loads(result.content)["status"] == QUOTA
    with pytest.raises(ToolPolicyDenied) as raised:
        middleware.wrap_tool_call(
            request(call_id="over-last"), lambda _request: pytest.fail("executed")
        )
    assert raised.value.reason_code == QUOTA


def test_parallel_quota_denials_in_one_model_turn_all_get_the_notice():
    _, _, middleware = service_middleware(wrap_up=QuotaWrapUp())
    use_up_the_limit(middleware)
    statuses = [
        json.loads(
            middleware.wrap_tool_call(
                request(call_id=f"parallel-{index}", ai_id="ai-one"),
                lambda _request: pytest.fail("executed"),
            ).content
        )["status"]
        for index in range(MAX_WRAP_UP_TURNS + 3)
    ]
    assert statuses == [QUOTA] * (MAX_WRAP_UP_TURNS + 3)


def test_other_denials_still_end_the_run_even_with_a_wrap_up():
    _, _, middleware = service_middleware(allowed=False, wrap_up=QuotaWrapUp())
    with pytest.raises(ToolPolicyDenied) as raised:
        middleware.wrap_tool_call(request(), lambda _request: pytest.fail("denied tool executed"))
    assert raised.value.reason_code != QUOTA


def test_the_async_path_gives_the_same_notice():
    _, _, middleware = service_middleware(wrap_up=QuotaWrapUp())
    use_up_the_limit(middleware)

    async def call():
        async def handler(_request):
            pytest.fail("denied handler executed")

        return await middleware.awrap_tool_call(request(call_id="call-1"), handler)

    result = asyncio.run(call())
    assert json.loads(result.content)["status"] == QUOTA


def test_a_real_agent_that_exhausts_its_reads_can_still_publish_its_answer():
    """한도를 조회로 다 쓴 모델이 안내를 받고 남은 답변 몫으로 사용자에게 답한다."""

    ctx, gateway, middleware = service_middleware(wrap_up=QuotaWrapUp(), limit=2)
    saved: list[str] = []
    answer = build_manager_answer_tool(
        SimpleNamespace(publish_answer=lambda context, text, call_id: saved.append(text) or "id"),
        context=ctx,
    )
    query = StructuredTool.from_function(
        func=lambda query="": "{}",
        name="memory_query",
        description="test read",
        args_schema={"type": "object", "properties": {"query": {"type": "string"}}},
    )
    calls: list[Any] = []
    script = [
        AIMessage(
            content="",
            tool_calls=[
                {"name": "memory_query", "args": {}, "id": f"read-{index}", "type": "tool_call"}
            ],
        )
        for index in range(3)
    ] + [
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "manager_answer",
                    "args": {"text": "확인한 범위에서 답합니다."},
                    "id": "answer-1",
                    "type": "tool_call",
                }
            ],
        ),
        final_message("저장했습니다."),
    ]
    graph = create_agent(
        model=ScriptedChatModel(responses=script, calls=calls),
        tools=[query, answer],
        middleware=[middleware],
        context_schema=StoreOsContext,
    )
    result = graph.invoke(
        {"messages": [{"role": "user", "content": "조회해 주세요."}]},
        context=StoreOsContext(StoreId("store-001")),
    )
    assert saved == ["확인한 범위에서 답합니다."]
    assert result["messages"][-1].text == "저장했습니다."
    notices = [
        message
        for message in result["messages"]
        if isinstance(message, ToolMessage) and message.status == "error"
    ]
    assert len(notices) == 1 and json.loads(notices[0].content)["status"] == QUOTA
    denials = [entry for entry in gateway.audit if entry["event"] == "deny"]
    assert [entry["reason_code"] for entry in denials] == [QUOTA]


def test_a_real_agent_without_the_wrap_up_loses_its_answer_as_before():
    """대조: 안내가 없으면 같은 스크립트에서 run이 멈추고 답변이 저장되지 않는다."""

    ctx, _, middleware = service_middleware(wrap_up=None, limit=2)
    saved: list[str] = []
    answer = build_manager_answer_tool(
        SimpleNamespace(publish_answer=lambda context, text, call_id: saved.append(text) or "id"),
        context=ctx,
    )
    query = StructuredTool.from_function(
        func=lambda query="": "{}",
        name="memory_query",
        description="test read",
        args_schema={"type": "object", "properties": {"query": {"type": "string"}}},
    )
    script = [
        AIMessage(
            content="",
            tool_calls=[
                {"name": "memory_query", "args": {}, "id": f"read-{index}", "type": "tool_call"}
            ],
        )
        for index in range(3)
    ] + [final_message("끝")]
    graph = create_agent(
        model=ScriptedChatModel(responses=script, calls=[]),
        tools=[query, answer],
        middleware=[middleware],
        context_schema=StoreOsContext,
    )
    with pytest.raises(ToolPolicyDenied):
        graph.invoke(
            {"messages": [{"role": "user", "content": "조회해 주세요."}]},
            context=StoreOsContext(StoreId("store-001")),
        )
    assert saved == []


# ---------------------------------------------------------------- 읽기 도구 어댑터


class Sources:
    def __init__(self) -> None:
        self.reads = 0

    def read(self, identity: Any, scope: Any) -> dict[str, Any]:
        self.reads += 1
        return {"schema_version": "manager-work-context.v1", "feature_id": "F05", "data": {}}


def read_parts(wrap_up: QuotaWrapUp | None, limit: int = 1) -> dict[str, Any]:
    ctx = make_run_context(
        capability="mgr01",
        tenant_id=TENANT,
        store_id=STORE,
        actor_id=SERVICE,
        actor_role="platform_service_account",
        caller_actor_id=OWNER,
    )
    authority = {"manager_stage": "agent", "acting_for_actor_id": OWNER, "acting_for_role": "owner"}
    ctx = replace(
        ctx,
        identity=replace(
            ctx.identity, auth_type="platform_service_account", authority_context=authority
        ),
        policy=replace(
            ctx.policy,
            tenant_id=TENANT,
            allowed_tools={
                name: TOOL_SPECS[name].action_risk_tier.value for name in MANAGER_TOOL_NAMES
            },
            autonomy_limits={"max_tool_calls": limit},
        ),
    )
    return {
        "ctx": ctx,
        "access": ConversationAccess(TENANT, OWNER, frozenset({STORE}), "owner"),
        "sources": Sources(),
        "gateway": StaticToolPolicyGateway(quota=CountingQuota()),
        "scope": type("Scope", (), {"tenant_id": TENANT})(),
        "assert_runnable": lambda: None,
        "quota_wrap_up": wrap_up,
    }


def test_a_quota_denied_read_returns_the_notice_and_reads_nothing():
    parts = read_parts(QuotaWrapUp())
    adapter = ManagerReadToolAdapter(**parts)
    adapter.call("manager_margin_evidence", {}, "read-1", turn_key="ai-1")
    assert parts["sources"].reads == 1
    notice = adapter.call("manager_margin_evidence", {}, "read-2", turn_key="ai-2")
    assert json.loads(notice)["status"] == QUOTA
    assert parts["sources"].reads == 1, "거부된 조회가 원천을 읽으면 안 된다"
    assert parts["gateway"].audit[-1]["event"] == "deny"
    assert parts["gateway"].audit[-1]["reason_code"] == QUOTA


def test_a_read_without_a_wrap_up_still_ends_the_run_on_quota():
    parts = read_parts(None)
    adapter = ManagerReadToolAdapter(**parts)
    adapter.call("manager_margin_evidence", {}, "read-1")
    with pytest.raises(ToolPolicyDenied) as raised:
        adapter.call("manager_margin_evidence", {}, "read-2")
    assert raised.value.reason_code == QUOTA


def test_a_read_that_ignores_the_notice_is_stopped_after_the_bound():
    parts = read_parts(QuotaWrapUp())
    adapter = ManagerReadToolAdapter(**parts)
    adapter.call("manager_margin_evidence", {}, "read-0", turn_key="ai-0")
    for index in range(MAX_WRAP_UP_TURNS):
        notice = adapter.call(
            "manager_margin_evidence", {}, f"over-{index}", turn_key=f"ai-{index + 1}"
        )
        assert json.loads(notice)["status"] == QUOTA
    with pytest.raises(ToolPolicyDenied):
        adapter.call("manager_margin_evidence", {}, "over-last", turn_key="ai-last")


def test_parallel_quota_denied_reads_in_one_model_turn_all_get_the_notice():
    parts = read_parts(QuotaWrapUp())
    adapter = ManagerReadToolAdapter(**parts)
    adapter.call("manager_margin_evidence", {}, "read-0", turn_key="ai-0")
    outcomes = [
        json.loads(
            adapter.call("manager_margin_evidence", {}, f"parallel-{index}", turn_key="ai-1")
        )["status"]
        for index in range(MAX_WRAP_UP_TURNS + 3)
    ]
    assert outcomes == [QUOTA] * (MAX_WRAP_UP_TURNS + 3)


def test_a_schema_rejected_read_still_ends_the_run_with_a_wrap_up():
    parts = read_parts(QuotaWrapUp(), limit=5)
    adapter = ManagerReadToolAdapter(**parts)
    with pytest.raises(ToolPolicyDenied) as raised:
        adapter.call("manager_margin_evidence", {"store_id": STORE}, "read-1", turn_key="ai-1")
    assert raised.value.reason_code != QUOTA
    assert parts["sources"].reads == 0


# ---------------------------------------------------------------- 마지막 답변 관문과의 접점

INVENTED = "마진은 150000원이고 단가 상승이 원인입니다."


def _margin_projection() -> dict[str, Any]:
    return {
        "schema_version": "manager-work-context.v1",
        "feature_id": "F05",
        "coverage": "complete",
        "data": {
            "business_date": "2026-10-09",
            "total_sales_krw": 180000,
            "total_direct_ingredient_cost_krw": 48000,
            "direct_cost_margin_rate": 0.733333,
            "forbidden_claims": ["operating_profit", "settlement_complete", "cash_reconciled"],
        },
        "missing_inputs": [],
    }


def _wrong_answer(index: int) -> AIMessage:
    wrong = "상품 직접원가 마진은 150000원입니다."
    claims = [
        {
            "claim_key": "direct_cost_margin_krw",
            "value": 150000,
            "evidence_ref": "margin-day:2026-10-09",
        }
    ]
    return AIMessage(
        content="",
        tool_calls=[
            {
                "name": "manager_answer",
                "args": {"text": wrong, "margin_claims": claims},
                "id": f"answer-{index}",
                "type": "tool_call",
            }
        ],
    )


def test_a_quota_notice_does_not_hide_a_withheld_answer_from_the_final_answer_gate():
    """보류된 답변 시도 뒤 한도 안내가 오면, 마지막 자유 문장은 여전히 고정 안내로 바뀐다.

    안내가 답변 도구의 결과처럼 보이면 '마지막 시도가 보류였다'는 판정이 가려져 근거 없는 마진
    문장이 그대로 게시된다(실제 모델 실행에서 발견). 안내는 답변 시도가 아니다.
    """

    from src.infrastructure.agents.manager_runner import _final_answer

    ctx, _, middleware = service_middleware(name="manager_answer", wrap_up=QuotaWrapUp(), limit=1)
    answer = build_manager_answer_tool(
        SimpleNamespace(publish_answer=lambda *_args: pytest.fail("a wrong answer was published")),
        context=ctx,
    )
    evidence = StructuredTool.from_function(
        func=lambda business_date: json.dumps(_margin_projection(), ensure_ascii=False),
        name="manager_margin_evidence",
        description="마진 근거 조회",
    )
    script = [
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "manager_margin_evidence",
                    "args": {"business_date": "2026-10-09"},
                    "id": "read-1",
                    "type": "tool_call",
                }
            ],
        ),
        # 한도 1 + 답변 도구 몫이 모두 보류로 쓰인 뒤의 다음 시도가 한도 거부를 받는다.
        *[_wrong_answer(index) for index in range(1 + RESERVED_ANSWER_CALLS + 1)],
        AIMessage(content=INVENTED),
    ]
    graph = create_agent(
        model=ScriptedChatModel(responses=script, calls=[]),
        tools=[evidence, answer],
        middleware=[middleware],
        context_schema=StoreOsContext,
    )
    result = graph.invoke(
        {"messages": [{"role": "user", "content": "어제 마진이 왜 이래?"}]},
        context=StoreOsContext(StoreId("store-001")),
    )
    notices = [
        message
        for message in result["messages"]
        if isinstance(message, ToolMessage) and QUOTA in str(message.content)
    ]
    assert len(notices) == 1, "한도 안내가 한 번 있어야 이 시험이 접점을 잰다"
    final = _final_answer(SimpleNamespace(values={"messages": result["messages"]}))
    assert final is not None and "150000" not in final and "numeric_mismatch" in final


def test_a_quota_notice_for_a_read_is_not_margin_evidence():
    from src.infrastructure.agents.tools.manager_margin_grounding import collect_margin_evidence

    notice = QuotaWrapUp().notice(QUOTA, "turn-1", tool_name=READ)
    message = ToolMessage(content=notice, name=READ, tool_call_id="read-9")
    assert collect_margin_evidence([message]) == ()
