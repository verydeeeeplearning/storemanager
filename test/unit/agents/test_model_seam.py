"""도너 모델 호출이 게이트웨이를 우회하지 못한다 — Phase 2.2 접합 센서.

PLAN: PLAN_45 Phase 2.2 · PLAN_27 ModelGateway 계약

도너는 `init_chat_model`을 직접 부른다 — privacy도, 예산도, 감사도 없는 경로다.
Store OS는 *모든* LLM 호출이 `ModelGatewayPort` 하나를 지나야 한다.
여기서 고정하는 것:

1. 🚨 **`token_budget` 미바인딩이면 팩토리 자체가 안 만들어진다**(무제한 지출 차단)
2. 모든 호출이 게이트웨이 `complete`로 간다 — 우회 경로 0
3. 요청이 **frozen identity·policy**를 싣는다(모델·인자가 아니라)
4. 게이트웨이 판정(BLOCK 등)을 **삼키지 않는다**
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import RuntimeControlKnobs
from src.infrastructure.agents.model_seam import GatewayBoundModelFactory

from test.builders import make_run_context


class _Gateway:
    def __init__(self, result: Any = "gateway-result") -> None:
        self.calls: list[tuple[Any, Any, Any]] = []
        self._result = result

    def complete(self, request: Any, policy: Any, budget: Any) -> Any:
        self.calls.append((request, policy, budget))
        return self._result


def _factory(gateway: _Gateway, ctx: Any = None) -> GatewayBoundModelFactory:
    return GatewayBoundModelFactory(ctx=ctx or make_run_context(), gateway=gateway)


def test_unbound_token_budget_blocks_factory_construction() -> None:
    """🚨 예산 없는 run은 모델을 만들 수조차 없다.

    도메인 `evaluate_budget`은 예산 미설정을 **무제한**으로 읽는다. 삭제된
    `capability_tick`이 그 앞에서 fail-closed 하던 전제를 여기서 되살린다.
    """
    ctx = make_run_context()
    unbudgeted = replace(ctx, control=RuntimeControlKnobs(max_turns=4))

    with pytest.raises(InvalidValue, match="token_budget"):
        GatewayBoundModelFactory(ctx=unbudgeted, gateway=_Gateway())


def test_every_call_reaches_the_gateway() -> None:
    gateway = _Gateway()
    model = _factory(gateway)("deepseek:deepseek-chat")

    result = model.invoke("무엇을 해야 하나")

    assert result == "gateway-result"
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


def test_gateway_verdict_is_returned_not_swallowed() -> None:
    """차단을 성공으로 오해시키지 않는다 — 결과를 그대로 돌려준다."""

    class _Blocked:
        decision = "BLOCK"
        reason = "provider deepseek not allowed"

    blocked = _Blocked()
    model = _factory(_Gateway(result=blocked))("deepseek:deepseek-chat")

    assert model.invoke("프롬프트") is blocked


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


@pytest.mark.parametrize(
    ("prompt", "expected"),
    [
        ("문자열", {"prompt": "문자열"}),
        (
            {"messages": [{"role": "user", "content": "x"}]},
            {"messages": [{"role": "user", "content": "x"}]},
        ),
    ],
    ids=["str", "dict"],
)
def test_prompt_shapes_are_normalised_into_the_request(prompt: Any, expected: dict) -> None:
    gateway = _Gateway()

    _factory(gateway)("deepseek:deepseek-chat").invoke(prompt)

    assert dict(gateway.calls[0][0].raw_payload) == expected


# ─────────────────────────────────────────────────────────────────────────────
# 실 게이트웨이 접합 — fake만 통과하는 접합은 접합이 아니다.
#
# 이 절을 쓰기 전 seam은 unit 테스트를 전부 통과하면서도 실 `StaticModelGateway`에서
# 전 호출이 BLOCK 됐다(2026-08-14). 세 번 막혔고 세 번 다 계약을 몰라서였다:
#   1. "PrivacyDecision missing"            → 판정을 아예 안 실었다
#   2. "PrivacyDecision does not bind"      → pd와 request의 redaction_profile이 어긋났다
#   3. "provider did not return measured usage" → (테스트 provider 쪽 문제)
# ─────────────────────────────────────────────────────────────────────────────


def _real_gateway(seen: list, *, provider_name: str = "deepseek"):
    from src.infrastructure.model.gateway import StaticModelGateway

    from test.builders import make_model_usage

    def provider(payload: Any):
        seen.append(dict(payload))
        return "제안", make_model_usage(input_tokens=120, output_tokens=45, model_name="claude")

    return StaticModelGateway(provider=provider, provider_name=provider_name, model_name="claude")


def test_real_gateway_admits_the_seam_and_measures_usage() -> None:
    """실 게이트웨이가 요청을 받아들이고 usage·비용·감사를 남긴다."""
    seen: list = []
    gateway = _real_gateway(seen)
    ctx = make_run_context(provider_allowlist=("deepseek",))

    result = GatewayBoundModelFactory(ctx=ctx, gateway=gateway)("deepseek:deepseek-chat").invoke(
        "지원금 공고 확인"
    )

    assert str(result.decision) not in {"ModelDecision.BLOCK", "BLOCK"}
    assert result.output_ref  # 텍스트가 돌아왔다
    assert result.usage["input_tokens"] == 120  # 계측된 usage
    assert result.usage["estimated_cost_krw"] >= 1  # 비용 산정
    assert len(seen) == 1
    assert len(gateway.audit) == 1  # 감사 1건


@pytest.mark.security
def test_real_gateway_blocks_a_provider_outside_the_frozen_allowlist() -> None:
    """🔒 allowlist 밖 provider는 **호출 자체가 일어나지 않는다**."""
    seen: list = []
    gateway = _real_gateway(seen, provider_name="openai")
    ctx = make_run_context(provider_allowlist=("deepseek",))

    result = GatewayBoundModelFactory(ctx=ctx, gateway=gateway)("x:y").invoke("프롬프트")

    assert "not allowed" in (result.reason or "")
    assert seen == []  # provider에 닿지 않았다
