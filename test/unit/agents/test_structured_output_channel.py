"""구조화 출력이 **끝까지 흐르는가** — 게이트웨이를 지나서도 (PLAN_46 Phase 3B).

**재현이 먼저 있었다.** fake 게이트웨이 + 실 `create_agent`로 돌렸더니:

    [gateway] tools in payload: ['response_format_19f8']   ← 이름만
    [gateway] response_format in payload: False
    langgraph.errors.GraphRecursionError: 상한 도달, 종료 조건 없음
    structured_response present: False

LangChain은 모델 `profile`이 native structured output을 광고하지 않으면
`ToolStrategy`로 내려간다 — 스키마를 **합성 툴**로 바꿔 도구 호출로 받는 방식이다.
그 채널이 F-11로 끊겨 있어 수렴하지 않았다. 모델이 "정답 JSON"을 텍스트로 완벽히
돌려줘도 마찬가지다. `ToolStrategy`는 텍스트를 읽지 않는다.

**그래서 F-12는 별도 수정이 없다** — F-11을 고치면 함께 풀린다. 이 파일이 그것을 고정한다.
"""

from __future__ import annotations

from typing import Any

import pytest
from langchain.agents import create_agent
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import ModelToolCall
from src.infrastructure.agents.model_seam import GatewayBoundModelFactory, _tool_schemas

from test.builders import make_run_context

_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"verdict": {"type": "string"}},
    "required": ["verdict"],
    "additionalProperties": False,
}


class _Result:
    def __init__(self, *, text: str = "", tool_calls: tuple[ModelToolCall, ...] = ()) -> None:
        self.decision = "EXECUTE"
        self.reason = None
        self.output_ref = text
        self.tool_calls = tool_calls


class _Gateway:
    """스키마를 보고 그에 맞는 도구 호출을 돌려주는 게이트웨이 자리.

    실 provider가 하는 일(스키마를 모델에 걸고, 모델이 호출을 낸다)의 **결과**만 흉내낸다.
    provider 자체는 `test/unit/model/test_provider_tool_channel.py`가 검증한다.
    """

    def __init__(self) -> None:
        self.requests: list[Any] = []

    def complete(self, request: Any, policy: Any, budget: Any) -> Any:
        self.requests.append(request)
        for schema in request.tool_schemas:
            name = schema.get("function", {}).get("name", "")
            if name.startswith("response_format"):
                return _Result(
                    tool_calls=(
                        ModelToolCall(name=name, arguments={"verdict": "지원 대상"}, call_id="c1"),
                    )
                )
        return _Result(text="도구 없음")


def _model(gateway: Any) -> Any:
    return GatewayBoundModelFactory(ctx=make_run_context(), gateway=gateway)("deepseek-chat")


def test_structured_output_arrives_through_the_gateway() -> None:
    """🚨 `response_format`을 건 에이전트가 `structured_response`를 **실제로** 낸다.

    수정 전에는 여기서 `GraphRecursionError`가 났다 — 합성 툴 호출이 영원히 오지 않아서.
    """
    gateway = _Gateway()
    agent = create_agent(model=_model(gateway), tools=[], response_format=_SCHEMA)

    out = agent.invoke({"messages": [{"role": "user", "content": "판정해라"}]})

    assert out.get("structured_response") == {"verdict": "지원 대상"}


def test_the_response_schema_reaches_the_gateway_as_a_tool_schema() -> None:
    """구조화 스키마가 **도구 스키마 채널**로 흐른다 — 별도 필드가 필요 없는 이유."""
    gateway = _Gateway()
    agent = create_agent(model=_model(gateway), tools=[], response_format=_SCHEMA)

    agent.invoke({"messages": [{"role": "user", "content": "판정해라"}]})

    first = gateway.requests[0]
    assert first.tool_schemas, "구조화 스키마가 게이트웨이에 도착하지 않았다"
    fn = first.tool_schemas[0]["function"]
    assert fn["parameters"]["required"] == ["verdict"], (
        f"스키마가 이름만 남고 내용이 사라졌다: {fn}"
    )


def test_bound_tool_schemas_are_carried_whole_not_by_name() -> None:
    """🚨 F-11의 본체 — 도구가 **스키마째** 실린다.

    이전 구현은 `[t.name for t in tools]`였다. 이름만으로는 모델이 인자를 채울 수 없다.
    """
    from langchain_core.tools import tool

    @tool
    def retrieve_store_profile(store_id: str, since: str) -> str:
        """매장 프로필을 조회한다."""
        return ""

    schemas = _tool_schemas([retrieve_store_profile])

    assert len(schemas) == 1
    params = schemas[0]["function"]["parameters"]
    assert set(params["properties"]) == {"store_id", "since"}, (
        f"도구 인자가 사라졌다 — 모델이 호출을 만들 수 없다: {params}"
    )


def test_tool_schemas_are_absent_when_nothing_is_bound() -> None:
    """도구를 안 걸었으면 채널도 비어 있다 — 빈 스키마로 provider를 혼란시키지 않는다."""
    assert _tool_schemas([]) == ()


@pytest.mark.security
def test_the_gateway_admits_on_a_budget_that_includes_the_tool_schemas() -> None:
    """🔴 예산이 스키마를 **센다** — 안 세면 모든 호출에서 조용히 과소 계상된다.

    `estimate_input_tokens`는 payload 전체를 직렬화해 바이트로 센다. 스키마를 admission
    **뒤에** 합류시키면 그 크기만큼 예산이 새고, ReAct는 매 턴 도구를 재바인딩하므로
    누수가 **체계적**이다.

    ⚠️ **estimator를 직접 부르면 이걸 검증하지 못한다.** 그건 "estimator가 tools 키를
    센다"는 사실만 보여줄 뿐, 게이트웨이가 **언제** 합류시키는지는 말해주지 않는다.
    그래서 여기서는 실 게이트웨이에 **메시지만으로는 통과하고 스키마까지 세면 초과**하는
    예산을 주고, 실제로 차단되는지 본다 — 합류가 admission 뒤로 밀리면 통과해 버린다.
    """
    from dataclasses import replace

    from src.domain.interfaces.ports import TokenBudget
    from src.domain.services.model_token_estimator import estimate_input_tokens
    from src.infrastructure.agents.model_seam import build_agent_model_request
    from src.infrastructure.model.gateway import StaticModelGateway

    # 🔑 정책이 이 provider·model을 **허용**해야 한다. 안 그러면 게이트웨이가 예산에
    #    닿기 전에 allowlist에서 차단하고, 테스트는 엉뚱한 이유로 초록이 된다
    #    (실제로 그랬다 — reason='model deepseek-chat not allowed', 2026-08-15).
    # identity.model_name도 맞춰야 한다 — 게이트웨이는 "run이 고정한 모델"과 실제 선택
    # 모델이 다르면 차단한다(frozen identity 불변식).
    ctx = make_run_context(provider_allowlist=("deepseek",), model_name="deepseek-chat")
    ctx = replace(
        ctx, policy=replace(ctx.policy, allowed_models=("deepseek-chat", "deepseek-reasoner"))
    )
    messages = {"messages": [{"role": "user", "content": "판정해라"}]}
    schemas = ({"type": "function", "function": {"name": "t", "parameters": _SCHEMA}},)

    _, messages_only = estimate_input_tokens(messages)
    _, with_tools = estimate_input_tokens({**messages, "tools": [dict(s) for s in schemas]})
    assert messages_only < with_tools, "스키마가 payload 크기를 늘리지 않는다(전제 붕괴)"

    # 메시지만이면 들어가고, 스키마까지 세면 넘치는 예산.
    tight = TokenBudget(
        max_input_tokens=(messages_only + with_tools) // 2,
        max_output_tokens=4_000,
        max_cost_krw=5_000,
    )
    called: list[Any] = []

    def _provider(payload: Any) -> Any:
        called.append(payload)
        raise AssertionError("예산을 넘겼는데 provider가 호출됐다")

    gateway = StaticModelGateway(
        provider=_provider, provider_name="deepseek", model_name="deepseek-chat"
    )
    request = build_agent_model_request(
        ctx,
        purpose="store_monitor",
        data_class="internal",
        prompt_ref="agent-prompt:deepseek-chat",
        raw_payload=messages,
        tool_schemas=schemas,
    )

    result = gateway.complete(request, ctx.policy, tight)

    # ⚠️ **사유를 정확히 고정한다.** "BLOCK이면 통과"로 두면 합류를 지워도(M17) 뒤로
    #    밀어도(M18) provider가 던진 예외를 게이트웨이가 실패 결과로 바꿔주는 바람에
    #    테스트가 빠져나간다 — 실제로 뮤테이션 2건이 그렇게 escape 했다(2026-08-15).
    #    막으려던 것은 "예산 초과 차단"이지 "어떤 이유로든 실패"가 아니다.
    assert result.reason == "input token budget admission failed", (
        f"예산 초과로 차단되지 않았다(reason={result.reason!r}). "
        "합류가 admission 뒤로 밀렸거나 아예 없다 — 그러면 모든 ReAct 턴에서 "
        "스키마 크기만큼 예산이 조용히 샌다(PLAN_46 Phase 3B)"
    )
    assert not called, "예산 초과인데 provider가 호출됐다"


@pytest.mark.security
def test_a_blocked_call_never_carries_tool_schemas_to_the_provider() -> None:
    """🔒 차단이면 스키마가 provider에 **닿지 않는다** — 실 게이트웨이로 확인한다.

    fake 게이트웨이로는 이걸 증명할 수 없다. 차단 판정을 하는 주체가 게이트웨이이므로
    그 자리를 fake로 바꾸면 검증 대상이 사라진다 — 접합부 양쪽 규칙(F-13)이 말하던 함정이
    정확히 이것이다. 그래서 여기서는 **실 `StaticModelGateway`** 를 쓴다.

    구조적으로 BLOCK은 `_decide` 직후 반환되어 스키마 합류 지점 **위에서** 끝난다.
    provider가 한 번도 안 불렸다는 것이 그 증거다.
    """
    from src.infrastructure.model.gateway import StaticModelGateway

    ctx = make_run_context()
    called: list[Any] = []

    def _provider(payload: Any) -> Any:
        called.append(payload)
        raise AssertionError("차단된 호출이 provider에 도달했다")

    gateway = StaticModelGateway(
        provider=_provider,
        # 🔒 정책 allowlist 밖 provider — 게이트웨이가 여기서 BLOCK 한다
        provider_name="not-in-allowlist",
        model_name="deepseek-chat",
    )

    from src.infrastructure.agents.model_seam import build_agent_model_request

    request = build_agent_model_request(
        ctx,
        purpose="store_monitor",
        data_class="internal",
        prompt_ref="agent-prompt:deepseek-chat",
        raw_payload={"messages": [{"role": "user", "content": "판정해라"}]},
        tool_schemas=({"type": "function", "function": {"name": "t", "parameters": _SCHEMA}},),
    )
    budget = ctx.control.token_budget
    assert budget is not None

    result = gateway.complete(request, ctx.policy, budget)

    assert str(result.decision).endswith("BLOCK"), f"차단되지 않았다: {result.decision}"
    assert not called, "차단됐는데 provider가 호출됐다 — 스키마가 밖으로 나갔다"
    assert result.tool_calls == (), "BLOCK 결과가 도구 호출을 실었다(fail-closed 붕괴)"


def test_an_unbudgeted_run_still_cannot_build_a_model() -> None:
    """기존 fail-closed가 그대로다 — 도구 채널을 열어도 예산 가드는 안 무너진다."""
    from dataclasses import replace

    from src.domain.interfaces.ports import RuntimeControlKnobs

    ctx = replace(make_run_context(), control=RuntimeControlKnobs(max_turns=4))
    with pytest.raises(InvalidValue, match="token_budget"):
        GatewayBoundModelFactory(ctx=ctx, gateway=_Gateway())
