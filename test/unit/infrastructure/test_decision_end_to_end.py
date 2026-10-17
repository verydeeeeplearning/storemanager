"""공급 지점부터 전송 직전까지 한 줄로 잇는다 (P71-DMW).

조립 시험(`test_decision_wiring.py`)은 어떤 객체가 나왔는지 묻고, 어댑터 시험은 어댑터 하나를
묻습니다.
이 파일은 근거 대조를 실제 조립 함수(`parts.build_agent_grounding`)로 만들고, 실제 공급 함수,
어댑터, dm1 게이트웨이, 예산 원장을 지나 **전송 직전의 provider 대역**까지 호출이 닿는지
묻습니다.
provider만 대역입니다(네트워크 호출 0). 소스를 읽는 센서와 부품별 시험이 모두 초록이어도 부품 사이
이음매가 끊겨 있으면 여기서만 드러납니다([[wiring-exists-vs-wiring-runs]]).

기존 review 경로(`ModelGrounding`)는 `GatewayBoundModel`을 지나는 텍스트 게이트웨이 대역을 씁니다.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest
from src.domain.value_objects.decision import PredicateAnswer
from src.infrastructure.agents.external.decision_grounding import (
    GROUNDING_QUESTION,
    DecisionGrounding,
)
from src.infrastructure.composition import config, decision_routing, parts
from src.infrastructure.model.decision_gateway import DecisionTransportError
from test.builders import make_run_context
from test.support import decision_kit as kit

CLAIM = "영업시간 게시 의무 대상이다"
QUOTES = ("영업소 내부에 영업시간을 게시하여야 한다",)


class _TextGateway:
    """기존 review 경로의 텍스트 게이트웨이 대역. 호출 횟수를 센다."""

    def __init__(self, verdict: str) -> None:
        self.verdict = verdict
        self.calls = 0

    def complete(self, request: Any, policy: Any, budget: Any) -> Any:
        self.calls += 1
        return SimpleNamespace(decision="EXECUTE", output_ref=self.verdict, tool_calls=())


def _granted_context() -> Any:
    """Decision 모델과 provider 허용이 얼린 정책에 들어 있는 run 문맥."""
    ctx = make_run_context()
    policy = replace(
        ctx.policy,
        allowed_models=(*ctx.policy.allowed_models, "gpt-6-luna"),
        provider_allowlist=(*ctx.policy.provider_allowlist, "openai"),
    )
    return replace(ctx, policy=policy)


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> Iterator[kit.ScriptedProvider]:
    for name in (
        "OPENAI_API_KEY",
        "STOREOS_DECISION_MODE",
        "STOREOS_DECISION_BREAKER_FAILURES",
        "STOREOS_DECISION_BREAKER_COOLDOWN_S",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(config, "state_db_dsn", lambda: None)
    scripted = kit.ScriptedProvider(
        kit.provider_decision((PredicateAnswer(GROUNDING_QUESTION, 0.99),))
    )
    monkeypatch.setattr(
        "src.infrastructure.model.decision_provider.make_openai_decision_provider",
        lambda **_kwargs: scripted,
    )
    decision_routing.reset_runtime_decision_state()
    yield scripted
    decision_routing.reset_runtime_decision_state()


def _grounding(ctx: Any, text_gateway: _TextGateway) -> DecisionGrounding:
    grounding = parts.build_agent_grounding(ctx=ctx, gateway=text_gateway)
    assert isinstance(grounding, DecisionGrounding)
    return grounding


def test_shadow_mode_reaches_the_provider_but_the_existing_judgment_decides(
    provider: kit.ScriptedProvider, caplog: pytest.LogCaptureFixture
) -> None:
    text = _TextGateway("UNGROUNDED")

    with caplog.at_level("INFO", logger="storeos.decision.shadow"):
        result = _grounding(_granted_context(), text).is_grounded(CLAIM, QUOTES)

    assert result is False, "기존 review 판단이 반환값이다"
    assert text.calls == 1
    assert len(provider.calls) == 1, "Decision 은 전송 직전까지 닿는다"
    assert CLAIM in provider.calls[0].input_text
    messages = [r.getMessage() for r in caplog.records]
    assert any(
        "consumer=grounding" in m
        and "probability=0.99" in m
        and "decision=accept" in m
        and "existing=ungrounded" in m
        and "agree=false" in m
        for m in messages
    ), messages


def test_on_mode_lets_a_confident_decision_skip_the_review_model(
    provider: kit.ScriptedProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STOREOS_DECISION_MODE", "on")
    text = _TextGateway("UNGROUNDED")

    result = _grounding(_granted_context(), text).is_grounded(CLAIM, QUOTES)

    assert result is True
    assert text.calls == 0, "확신 구간에서는 비싼 review 모델을 부르지 않는다"
    assert len(provider.calls) == 1


def test_a_run_without_the_policy_grant_degrades_to_the_review_model_before_the_provider(
    provider: kit.ScriptedProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """배포 전에 얼린 run 처럼 정책에 허용이 없으면 호출 전에 막히고 기존 경로가 판단한다."""
    monkeypatch.setenv("STOREOS_DECISION_MODE", "on")
    text = _TextGateway("GROUNDED")

    result = _grounding(make_run_context(), text).is_grounded(CLAIM, QUOTES)

    assert result is True
    assert provider.calls == []
    assert text.calls == 1


def test_a_provider_outage_trips_the_circuit_and_stops_calling_it(
    provider: kit.ScriptedProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STOREOS_DECISION_MODE", "on")
    monkeypatch.setenv("STOREOS_DECISION_BREAKER_FAILURES", "2")
    provider.outcomes = [DecisionTransportError("APIConnectionError", transient=False)]
    text = _TextGateway("GROUNDED")
    grounding = _grounding(_granted_context(), text)

    results = [grounding.is_grounded(f"{CLAIM} {index}", QUOTES) for index in range(5)]

    assert results == [True] * 5, "장애 중에도 판정은 기존 경로가 낸다"
    assert text.calls == 5
    assert len(provider.calls) == 2, "연속 실패 2회 뒤에는 provider 를 더 부르지 않는다"
