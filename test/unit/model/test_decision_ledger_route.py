"""예산 원장은 `decision` 라우트를 정책이 허용할 때만 푼다 (dm1).

게이트웨이가 먼저 막더라도 원장은 자기 입구에서 한 번 더 확인한다. 원장은 호출자가 준 모델 이름이
아니라 고정된 정책에서 청구 대상 모델을 정하기 때문이다.
"""

from __future__ import annotations

import pytest
from src.domain.value_objects.decision import DECISION_MODEL
from src.infrastructure.model.budget_ledger import (
    InMemoryModelBudgetLedger,
    PlatformCorpusBudgetLedger,
)
from test.support.decision_kit import budget, model_request, policy, provider_decision

_KW = dict(
    estimator_version="utf8-json-bytes-v1",
    estimated_input_tokens=100,
    reserved_output_tokens=0,
    reserved_cost_krw=1,
)


def test_a_decision_route_request_is_charged_to_the_pinned_model() -> None:
    ledger = InMemoryModelBudgetLedger()
    request = model_request()
    assert ledger.reserve(request, policy(), budget(), **_KW).allowed
    record = next(iter(ledger._records.values()))
    assert record.model_name == DECISION_MODEL


def test_the_policy_must_allow_the_model() -> None:
    ledger = InMemoryModelBudgetLedger()
    reservation = ledger.reserve(
        model_request(), policy(allowed_models=("deepseek-chat",)), budget(), **_KW
    )
    assert not reservation.allowed and "policy mismatch" in (reservation.reason or "")


def test_the_provider_must_be_allowed_by_request_and_policy() -> None:
    ledger = InMemoryModelBudgetLedger()
    assert not ledger.reserve(
        model_request(provider_allowlist=("deepseek",)), policy(), budget(), **_KW
    ).allowed
    assert not ledger.reserve(
        model_request(), policy(provider_allowlist=("deepseek",)), budget(), **_KW
    ).allowed


def test_the_identity_route_is_unchanged() -> None:
    ledger = InMemoryModelBudgetLedger()
    request = model_request(model_route="identity", provider_allowlist=("deepseek",))
    assert ledger.reserve(request, policy(), budget(), **_KW).allowed
    assert next(iter(ledger._records.values())).model_name == "deepseek-chat"


def test_settlement_must_name_the_pinned_model() -> None:
    ledger = InMemoryModelBudgetLedger()
    request = model_request()
    assert ledger.reserve(request, policy(), budget(), **_KW).allowed
    wrong = {
        "input_tokens": 100,
        "output_tokens": 5,
        "model_name": "gpt-6-luna-2026-10-01",
        "latency_ms": 1,
        "estimated_cost_krw": 1,
        "usage_provenance": "measured",
        "usage_estimator_version": "provider-reported",
    }
    with pytest.raises(ValueError, match="identity mismatch"):
        ledger.settle(request, wrong)  # type: ignore[arg-type]
    assert provider_decision().model == DECISION_MODEL


def test_a_run_less_evaluation_ledger_must_opt_in_to_the_route_and_the_purpose() -> None:
    request = model_request()  # purpose "eval", route "decision"
    default = PlatformCorpusBudgetLedger(ceiling_krw=100)
    refused = default.reserve(request, policy(), budget(), **_KW)
    assert not refused.allowed and "accepts only" in (refused.reason or "")

    evaluation = PlatformCorpusBudgetLedger(
        ceiling_krw=100,
        allowed_purposes=frozenset({"eval"}),
        allowed_routes=frozenset({"decision"}),
    )
    assert evaluation.reserve(request, policy(), budget(), **_KW).allowed
    # 전용 원장은 일반 에이전트 호출(identity 라우트)을 받지 않는다.
    identity_call = model_request(request_id="req-2", model_route="identity")
    assert not evaluation.reserve(identity_call, policy(), budget(), **_KW).allowed
