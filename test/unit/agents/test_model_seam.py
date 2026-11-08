"""도너 모델 호출이 게이트웨이를 우회하지 못한다 — Phase 2.2 접합 센서.

PLAN: PLAN_45 Phase 2.2 · 3.1 · PLAN_27 ModelGateway 계약

도너는 `init_chat_model`을 직접 부른다 — privacy도, 예산도, 감사도 없는 경로다.
Store OS는 *모든* LLM 호출이 `ModelGatewayPort` 하나를 지나야 한다.
여기서 고정하는 것:

1. 🚨 **`token_budget` 미바인딩이면 팩토리 자체가 안 만들어진다**(무제한 지출 차단)
2. 모든 호출이 게이트웨이 `complete`로 간다 — `bind_tools` 이후에도 우회 경로 0
3. 요청이 **frozen identity·policy**를 싣는다(모델·인자가 아니라)
4. 게이트웨이 차단을 **빈 응답으로 위장하지 않는다**
5. seam이 **실제 소비자**(`create_deep_agent`)에 실제로 꽂힌다
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage
from src.domain.errors import BudgetExhausted, InvalidValue
from src.domain.interfaces.ports import ModelToolCall, RuntimeControlKnobs
from src.infrastructure.agents.model_seam import GatewayBoundModelFactory, ModelCallBlocked
from src.infrastructure.model.monthly_budget import (
    MONTHLY_BUDGET_DISABLED_REASON,
    MONTHLY_BUDGET_EXHAUSTED_REASON,
)
from src.infrastructure.runtime.tick import classify_run_failure

from test.builders import make_run_context


class _Result:
    """게이트웨이 `ModelResult` 자리 — seam이 읽는 필드만 갖춘다."""

    def __init__(
        self,
        *,
        decision: str = "EXECUTE",
        output_ref: str | None = "gateway-result",
        tool_calls: tuple[ModelToolCall, ...] = (),
        reason: str | None = None,
    ) -> None:
        self.decision = decision
        self.output_ref = output_ref
        self.tool_calls = tool_calls
        self.reason = reason


class _Gateway:
    def __init__(self, result: Any = None) -> None:
        self.calls: list[tuple[Any, Any, Any]] = []
        self._result = result if result is not None else _Result()

    def complete(self, request: Any, policy: Any, budget: Any) -> Any:
        self.calls.append((request, policy, budget))
        return self._result


def _factory(gateway: _Gateway, ctx: Any = None) -> GatewayBoundModelFactory:
    return GatewayBoundModelFactory(ctx=ctx or make_run_context(), gateway=gateway)


def test_unbound_token_budget_blocks_factory_construction() -> None:
    """🚨 예산 없는 run은 모델을 만들 수조차 없다.

    예산 미설정(0/None)은 **무제한**으로 읽히던 규칙이었다(그 도메인 함수 `evaluate_budget`은
    2026-10-07 PLAN_70 에서 지웠다). 삭제된 `capability_tick`이 그 앞에서 fail-closed 하던
    전제를 여기서 되살린다.
    """
    ctx = make_run_context()
    unbudgeted = replace(ctx, control=RuntimeControlKnobs(max_turns=4))

    with pytest.raises(InvalidValue, match="token_budget"):
        GatewayBoundModelFactory(ctx=unbudgeted, gateway=_Gateway())


def test_every_call_reaches_the_gateway() -> None:
    gateway = _Gateway()
    model = _factory(gateway)("deepseek:deepseek-chat")

    assert model.invoke("무엇을 해야 하나").content == "gateway-result"
    assert len(gateway.calls) == 1


def test_request_carries_frozen_identity_and_policy_not_caller_values() -> None:
    gateway = _Gateway()
    ctx = make_run_context()

    _factory(gateway, ctx)("deepseek:deepseek-chat").invoke("프롬프트")

    request, policy, budget = gateway.calls[0]
    assert request.identity is ctx.identity  # frozen identity 그대로
    assert policy is ctx.policy
    assert budget is ctx.control.token_budget
    assert request.provider_allowlist == ctx.policy.provider_allowlist
    assert request.model_policy_version == ctx.identity.model_policy_version


@pytest.mark.security
def test_gateway_block_raises_instead_of_returning_an_empty_answer() -> None:
    """🚨 차단을 빈 메시지로 돌려주면 ReAct 루프가 조용히 끝난다.

    `BaseChatModel` 계약에는 '차단' 반환값이 없다 — raise가 유일한 fail-closed 표현이다.
    """
    blocked = _Result(decision="BLOCK", output_ref=None, reason="provider not allowed")
    model = _factory(_Gateway(result=blocked))("deepseek:deepseek-chat")

    with pytest.raises(ModelCallBlocked, match="provider not allowed"):
        model.invoke("프롬프트")


@pytest.mark.parametrize("decision", ["BLOCK", "ModelDecision.BLOCK"])
def test_monthly_budget_refusal_keeps_its_typed_outer_failure(decision):
    gateway = _Gateway(_Result(decision=decision, reason=MONTHLY_BUDGET_EXHAUSTED_REASON))
    model = _factory(gateway)("deepseek:deepseek-chat")
    with pytest.raises(BudgetExhausted) as blocked:
        model.invoke("예산 한도를 넘겨 실행하지 않습니다")
    failure = classify_run_failure(blocked.value)
    assert failure.failure_class == "budget_exhausted"
    assert not failure.retryable
    assert len(gateway.calls) == 1


@pytest.mark.parametrize(
    "reason",
    [
        "provider not allowed",
        MONTHLY_BUDGET_DISABLED_REASON,
        None,
        MONTHLY_BUDGET_EXHAUSTED_REASON + " untrusted suffix",
    ],
)
def test_other_gateway_refusals_keep_their_existing_failure(reason):
    model = _factory(_Gateway(_Result(decision="BLOCK", reason=reason)))("deepseek:deepseek-chat")
    with pytest.raises(ModelCallBlocked):
        model.invoke("차단을 성공으로 바꾸지 않습니다")


def test_model_output_text_cannot_select_a_budget_failure():
    model = _factory(_Gateway(_Result(output_ref=MONTHLY_BUDGET_EXHAUSTED_REASON)))(
        "deepseek:deepseek-chat"
    )
    assert model.invoke("일반 응답").content == MONTHLY_BUDGET_EXHAUSTED_REASON


@pytest.mark.parametrize("model_string", ["", "   ", None, 123])
def test_blank_model_string_fails_closed(model_string: object) -> None:
    with pytest.raises(InvalidValue, match="model_string"):
        _factory(_Gateway())(model_string)  # type: ignore[arg-type]


def test_each_call_gets_a_distinct_request_id() -> None:
    """request_id가 겹치면 감사·추적이 섞인다."""
    gateway = _Gateway()
    model = _factory(gateway)("deepseek:deepseek-chat")

    model.invoke("첫 번째")
    model.invoke("두 번째")

    first, second = (call[0] for call in gateway.calls)
    assert first.request_id != second.request_id


def test_messages_reach_the_gateway_in_a_scannable_shape() -> None:
    """게이트웨이 PII 스캐너는 `{"role","content"}` 리스트를 읽는다 — 형상이 곧 검사 가능성이다."""
    gateway = _Gateway()

    _factory(gateway)("deepseek:deepseek-chat").invoke([HumanMessage(content="지원금 확인")])

    assert dict(gateway.calls[0][0].raw_payload) == {
        "messages": [{"role": "user", "content": "지원금 확인"}]
    }


# ─────────────────────────────────────────────────────────────────────────────
# 실제 소비자 접합 — Phase 3.1
#
# 이 절을 쓰기 전 seam은 위 센서를 전부 통과하면서도 도너 조립에서 깨졌다(2026-08-14):
#   build_patrol_agent(container, model=<GatewayBoundModel>)
#     -> AttributeError: 'GatewayBoundModel' object has no attribute 'count'
# "도너가 쓰는 건 결국 프롬프트→텍스트"라는 추론이 틀렸다 — ReAct는 도구를 바인딩한다.
# ─────────────────────────────────────────────────────────────────────────────


def test_seam_is_a_real_chat_model() -> None:
    assert isinstance(_factory(_Gateway())("deepseek:deepseek-chat"), BaseChatModel)


def test_donor_agent_builder_accepts_the_seam() -> None:
    """🔍 실제 소비자에 꽂힌다 — fake만 통과하는 접합은 접합이 아니다."""
    from src.infrastructure.agents.apps import build_patrol_agent
    from src.infrastructure.agents.config.container import build_container

    model = _factory(_Gateway())("deepseek:deepseek-chat")

    assert build_patrol_agent(build_container(), model=model) is not None


@pytest.mark.security
def test_tool_binding_does_not_create_a_bypass() -> None:
    """🔒 `bind_tools` 이후에도 호출은 게이트웨이로 간다 — 바인딩은 경로를 바꾸지 않는다.

    ⚠️ **이 테스트의 fake가 F-11을 가리고 있었다** (2026-08-15 정정). 예전에는
    `type("T", (), {"name": ...})()` 같은 맨 객체를 도구로 넘기고 payload에 이름이
    실렸는지만 봤다. production은 `create_agent`에서 **진짜 `BaseTool`** 이 오는데,
    이름만 검사하는 fake는 "스키마가 사라진다"는 사실을 통과시켰다.

    이제 진짜 도구를 넘기고, 스키마가 `tool_schemas`로 **온전히** 흐르는지 본다.
    """
    from langchain_core.tools import tool

    @tool
    def grant_api_fetch(region: str) -> str:
        """지원사업 공고를 조회한다."""
        return ""

    gateway = _Gateway()
    bound = _factory(gateway)("deepseek:deepseek-chat").bind_tools([grant_api_fetch])

    bound.invoke("공고 조회")

    assert len(gateway.calls) == 1
    request = gateway.calls[0][0]
    # 도구는 메시지가 아니다 — payload에 새면 PII 스캐너 형상 계약이 흔들린다.
    assert "tools" not in request.raw_payload
    fn = request.tool_schemas[0]["function"]
    assert fn["name"] == "grant_api_fetch"
    assert set(fn["parameters"]["properties"]) == {"region"}


def test_gateway_tool_calls_surface_as_langchain_tool_calls() -> None:
    """게이트웨이가 실어 보낸 도구 호출이 ReAct가 읽는 형태로 나온다."""
    call = ModelToolCall(name="grant_api_fetch", arguments={"region": "seoul"}, call_id="c1")
    gateway = _Gateway(result=_Result(output_ref="", tool_calls=(call,)))

    message = _factory(gateway)("deepseek:deepseek-chat").invoke("공고 조회")

    assert message.tool_calls == [
        {"name": "grant_api_fetch", "args": {"region": "seoul"}, "id": "c1", "type": "tool_call"}
    ]


# ─────────────────────────────────────────────────────────────────────────────
# 실 게이트웨이 접합 — fake만 통과하는 접합은 접합이 아니다.
#
# seam은 한때 unit을 전부 통과하면서 실 `StaticModelGateway`에서 전 호출이 BLOCK 됐다
# (2026-08-14). 세 번 막혔고 세 번 다 계약을 몰라서였다:
#   1. "PrivacyDecision missing"            → 판정을 아예 안 실었다
#   2. "PrivacyDecision does not bind"      → pd와 request의 redaction_profile이 어긋났다
#   3. "provider did not return measured usage" → (테스트 provider 쪽 문제)
# ─────────────────────────────────────────────────────────────────────────────


def _real_gateway(seen: list, *, provider_name: str = "deepseek", tool_calls: tuple = ()):
    from src.infrastructure.model.gateway import StaticModelGateway

    from test.builders import make_model_usage

    def provider(payload: Any):
        seen.append(dict(payload))
        usage = make_model_usage(input_tokens=120, output_tokens=45, model_name="claude")
        return ("제안", usage, tool_calls) if tool_calls else ("제안", usage)

    return StaticModelGateway(provider=provider, provider_name=provider_name, model_name="claude")


def test_real_gateway_admits_the_seam_and_measures_usage() -> None:
    """실 게이트웨이가 요청을 받아들이고 usage·비용·감사를 남긴다."""
    seen: list = []
    gateway = _real_gateway(seen)
    ctx = make_run_context(provider_allowlist=("deepseek",))

    message = GatewayBoundModelFactory(ctx=ctx, gateway=gateway)("deepseek:deepseek-chat").invoke(
        "지원금 공고 확인"
    )

    assert message.content  # 텍스트가 돌아왔다
    assert len(seen) == 1
    assert len(gateway.audit) == 1  # 감사 1건


def test_real_gateway_carries_tool_calls_end_to_end() -> None:
    """provider→게이트웨이→seam→ReAct까지 도구 호출이 살아서 도착한다."""
    call = ModelToolCall(name="grant_api_fetch", arguments={"region": "seoul"}, call_id="c1")
    ctx = make_run_context(provider_allowlist=("deepseek",))

    message = GatewayBoundModelFactory(ctx=ctx, gateway=_real_gateway([], tool_calls=(call,)))(
        "deepseek:deepseek-chat"
    ).invoke("공고 조회")

    assert [c["name"] for c in message.tool_calls] == ["grant_api_fetch"]


@pytest.mark.security
def test_real_gateway_blocks_a_provider_outside_the_frozen_allowlist() -> None:
    """🔒 allowlist 밖 provider는 **호출 자체가 일어나지 않는다**."""
    seen: list = []
    gateway = _real_gateway(seen, provider_name="openai")
    ctx = make_run_context(provider_allowlist=("deepseek",))

    with pytest.raises(ModelCallBlocked, match="not allowed"):
        GatewayBoundModelFactory(ctx=ctx, gateway=gateway)("x:y").invoke("프롬프트")

    assert seen == []  # provider에 닿지 않았다
