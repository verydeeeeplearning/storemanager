"""Decision 게이트웨이 조립 — composition root 의 배선 규칙 (dm1)."""

from __future__ import annotations

from typing import Any

import pytest
from src.domain.interfaces.ports import DecisionModelPort
from src.infrastructure.composition.decision_model import build_decision_model_gateway
from src.infrastructure.model.audit_sink import RepositoryAuditSink
from src.infrastructure.model.budget_ledger import (
    InMemoryModelBudgetLedger,
    PostgresModelBudgetLedger,
)
from src.infrastructure.model.decision_gateway import DecisionModelGateway
from src.infrastructure.observability.tracing_decision_gateway import TracingDecisionGateway
from test.support.decision_kit import budget, decision_request, policy


def _refuse_connection() -> Any:
    raise AssertionError("조립은 연결을 열지 않는다")


def test_without_a_key_the_gateway_answers_failed_instead_of_raising(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    gateway = build_decision_model_gateway()
    assert isinstance(gateway, DecisionModelPort)
    result = gateway.decide(decision_request(), policy(), budget())  # type: ignore[attr-defined]
    assert result.status == "failed" and "not configured" in (result.reason or "")


def test_a_key_from_the_environment_configures_the_openai_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-real")
    gateway = build_decision_model_gateway()
    assert isinstance(gateway, DecisionModelGateway) and gateway.provider is not None
    assert (gateway.provider_name, gateway.model_name) == ("openai", "gpt-6-luna")
    assert isinstance(gateway.budget_ledger, InMemoryModelBudgetLedger)


def test_a_connection_factory_wires_the_durable_ledger_and_the_audit_sink() -> None:
    gateway = build_decision_model_gateway(_refuse_connection, api_key="sk-test-not-real")
    assert isinstance(gateway, DecisionModelGateway)
    assert isinstance(gateway.budget_ledger, PostgresModelBudgetLedger)
    assert isinstance(gateway.audit_sink, RepositoryAuditSink)


def test_an_injected_ledger_wins_over_the_default_durable_one() -> None:
    ledger = InMemoryModelBudgetLedger()
    gateway = build_decision_model_gateway(
        _refuse_connection, api_key="sk-test-not-real", budget_ledger=ledger
    )
    assert isinstance(gateway, DecisionModelGateway) and gateway.budget_ledger is ledger


def test_the_attempt_cap_is_passed_through_and_bounded() -> None:
    gateway = build_decision_model_gateway(api_key="sk-test-not-real", max_attempts=1)
    assert isinstance(gateway, DecisionModelGateway) and gateway.max_attempts == 1
    with pytest.raises(ValueError, match="max_attempts"):
        build_decision_model_gateway(api_key="sk-test-not-real", max_attempts=99)


def test_a_tracer_wraps_the_gateway_in_the_tracing_decorator() -> None:
    wrapped = build_decision_model_gateway(
        api_key="sk-test-not-real", tracer=object(), context_for=lambda _r: object()
    )
    assert isinstance(wrapped, TracingDecisionGateway)
    assert isinstance(wrapped.inner, DecisionModelGateway)
