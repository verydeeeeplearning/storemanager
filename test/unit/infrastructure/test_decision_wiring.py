"""Decision 소비자의 조립 - 키, 모드, 회로 차단이 실제로 꽂히는가 (P71-DM2, P71-DMW).

소스를 읽는 센서는 호출부가 옳아도 값이 버려지는 결함을 못 잡습니다
([[wiring-exists-vs-wiring-runs]]). 그래서 여기서는 조립 함수를 실제로 실행하고 어떤 객체가
나왔는지 묻습니다. 네트워크 호출은 없습니다(포트를 만들기만 하고 `decide`는 부르지 않습니다).

포트 공급 지점은 하나(`runtime_decision_port`)입니다.

| 조건 | 결과 |
|---|---|
| `STOREOS_DECISION_MODE=off` | `None`, 기존 경로 |
| `OPENAI_API_KEY` 없음 | `None`, 기존 경로 |
| 호출 문맥(신원, 정책, 예산)을 만들 수 없음 | `None`, 기존 경로 |
| 위 셋이 모두 아님 | dm1 게이트웨이를 지나는 어댑터 |
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from src.domain.errors import InvalidValue
from src.domain.interfaces.ports.runtime_decision import (
    DecisionMode,
    RuntimeDecisionPort,
    ShadowRecorder,
)
from src.domain.services.decision_routing import DEFAULT_DECISION_THRESHOLDS
from src.domain.value_objects.decision import DECISION_MODEL, DECISION_PROVIDER
from src.infrastructure.agents.external.decision_grounding import DecisionGrounding
from src.infrastructure.agents.external.grounding import ModelGrounding
from src.infrastructure.composition import config, decision_routing, parts
from src.infrastructure.model.decision_gateway import DecisionModelGateway
from src.infrastructure.model.runtime_decision_port import (
    DecisionCallContext,
    GatewayRuntimeDecisionPort,
)
from test.builders import make_identity, make_policy, make_run_context
from test.support.runtime_decision import RecordingShadowPort, ScriptedDecisionPort, predicate_reply

_TENANT = "11111111-1111-1111-1111-111111111111"
_ACTOR = "22222222-2222-4222-8222-222222222222"


@pytest.fixture(autouse=True)
def _clean_decision_state(monkeypatch: pytest.MonkeyPatch) -> Any:
    """각 시험은 환경 변수와 공유 상태가 비어 있는 데서 시작한다."""
    for name in (
        "OPENAI_API_KEY",
        "STOREOS_DECISION_MODE",
        "STOREOS_DECISION_BREAKER_FAILURES",
        "STOREOS_DECISION_BREAKER_COOLDOWN_S",
        "STOREOS_DECISION_INTENT_ACCEPT_MIN",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(config, "state_db_dsn", lambda: None)
    # 가짜 DSN 으로 실제 커넥션 풀(백그라운드 스레드)을 열지 않는다.
    monkeypatch.setattr(config, "_conn_factory", lambda _dsn: lambda: None)
    decision_routing.reset_runtime_decision_state()
    yield
    decision_routing.reset_runtime_decision_state()


def _call_context() -> DecisionCallContext:
    from src.domain.interfaces.ports import TokenBudget

    return DecisionCallContext(
        identity=replace(make_identity(), tenant_id=_TENANT),
        policy=replace(make_policy(), tenant_id=_TENANT),
        budget=TokenBudget(max_input_tokens=8000, max_output_tokens=512, max_cost_krw=50),
    )


# -- 모드 --------------------------------------------------------------------


def test_the_mode_defaults_to_shadow() -> None:
    assert decision_routing.decision_mode({}) is DecisionMode.SHADOW


@pytest.mark.parametrize(
    ("value", "expected"),
    [("off", DecisionMode.OFF), ("shadow", DecisionMode.SHADOW), ("on", DecisionMode.ON)],
)
def test_the_mode_is_read_from_the_environment(value: str, expected: DecisionMode) -> None:
    assert decision_routing.decision_mode({"STOREOS_DECISION_MODE": value}) is expected


def test_the_mode_ignores_case_and_surrounding_spaces() -> None:
    assert decision_routing.decision_mode({"STOREOS_DECISION_MODE": " ON "}) is DecisionMode.ON


def test_an_unknown_mode_fails_fast_instead_of_enabling_the_decision() -> None:
    with pytest.raises(InvalidValue):
        decision_routing.decision_mode({"STOREOS_DECISION_MODE": "maybe"})


# -- 공급 지점 ---------------------------------------------------------------


def test_without_an_openai_key_there_is_no_port() -> None:
    assert decision_routing.runtime_decision_port(_call_context()) is None


def test_with_the_mode_off_there_is_no_port_even_with_a_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("STOREOS_DECISION_MODE", "off")

    assert decision_routing.runtime_decision_port(_call_context()) is None


def test_without_a_call_context_there_is_no_port(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    assert decision_routing.runtime_decision_port(None) is None


def test_with_a_key_the_supplier_returns_an_adapter_over_the_decision_gateway(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    context = _call_context()

    port = decision_routing.runtime_decision_port(context)

    assert isinstance(port, GatewayRuntimeDecisionPort)
    assert isinstance(port, RuntimeDecisionPort) and isinstance(port, ShadowRecorder)
    assert isinstance(port.gateway, DecisionModelGateway)
    assert port.context is context
    assert port.model_name == DECISION_MODEL


def test_the_consumer_gateway_does_not_retry_because_the_fallback_is_the_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`timeout_s`는 한 번의 대기 상한이다. 재시도가 켜져 있으면 상한이 두 배가 된다."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    port = decision_routing.runtime_decision_port(_call_context())

    assert isinstance(port, GatewayRuntimeDecisionPort)
    assert port.gateway.max_attempts == 1


def test_gateway_and_breaker_are_shared_across_ports(monkeypatch: pytest.MonkeyPatch) -> None:
    """회로 차단은 provider 단위 상태다. 호출 문맥마다 새로 만들면 아무것도 막지 못한다."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    first = decision_routing.runtime_decision_port(_call_context())
    second = decision_routing.runtime_decision_port(_call_context())

    assert isinstance(first, GatewayRuntimeDecisionPort)
    assert isinstance(second, GatewayRuntimeDecisionPort)
    assert first.gateway is second.gateway
    assert first.breaker is second.breaker


def test_the_breaker_settings_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("STOREOS_DECISION_BREAKER_FAILURES", "7")
    monkeypatch.setenv("STOREOS_DECISION_BREAKER_COOLDOWN_S", "12.5")

    port = decision_routing.runtime_decision_port(_call_context())

    assert isinstance(port, GatewayRuntimeDecisionPort)
    assert port.breaker is not None
    assert port.breaker.failure_threshold == 7
    assert port.breaker.cooldown_s == 12.5


def test_the_breaker_defaults_are_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    port = decision_routing.runtime_decision_port(_call_context())

    assert isinstance(port, GatewayRuntimeDecisionPort)
    assert port.breaker is not None
    assert 1 <= port.breaker.failure_threshold <= 20
    assert 1.0 <= port.breaker.cooldown_s <= 600.0


def test_a_bad_breaker_value_fails_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("STOREOS_DECISION_BREAKER_FAILURES", "0")

    with pytest.raises(RuntimeError):
        decision_routing.runtime_decision_port(_call_context())


def test_a_database_makes_the_ledger_and_the_audit_durable(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.infrastructure.model.audit_sink import RepositoryAuditSink
    from src.infrastructure.model.spend_ledger import PostgresRunlessSpendLedger

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(config, "state_db_dsn", lambda: "postgresql://unused/unused")

    port = decision_routing.runtime_decision_port(_call_context())

    assert isinstance(port, GatewayRuntimeDecisionPort)
    assert isinstance(port.gateway.budget_ledger, PostgresRunlessSpendLedger), (
        "run 이 없는 지출 원장이어야 한다. run 범위 원장은 살아 있는 리스를 요구한다"
    )
    assert isinstance(port.gateway.audit_sink, RepositoryAuditSink)
    assert port.audit_sink is port.gateway.audit_sink


# -- 정책 허용 ---------------------------------------------------------------


def test_policy_grants_are_empty_when_the_decision_is_not_enabled() -> None:
    assert decision_routing.policy_grants({}) == ((), ())
    off = {"OPENAI_API_KEY": "k", "STOREOS_DECISION_MODE": "off"}
    assert decision_routing.policy_grants(off) == ((), ())


def test_policy_grants_name_exactly_the_decision_model_and_provider_when_enabled() -> None:
    models, providers = decision_routing.policy_grants({"OPENAI_API_KEY": "sk-test"})

    assert models == (DECISION_MODEL,)
    assert providers == (DECISION_PROVIDER,)


# -- 근거 대조 ---------------------------------------------------------------


def test_grounding_without_a_port_is_the_existing_model_grounding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(decision_routing, "runtime_decision_port", lambda *a, **k: None)

    grounding = parts.build_agent_grounding(ctx=make_run_context(), gateway=object())

    assert isinstance(grounding, ModelGrounding)


def test_grounding_with_a_port_puts_the_decision_in_front_of_the_review_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    port = ScriptedDecisionPort(predicate_reply("claim_follows_from_quotes", 0.99))
    monkeypatch.setattr(decision_routing, "runtime_decision_port", lambda *a, **k: port)
    ctx = make_run_context()

    grounding = parts.build_agent_grounding(ctx=ctx, gateway=object())

    assert isinstance(grounding, DecisionGrounding)
    assert isinstance(grounding.fallback, ModelGrounding), "기존 review 경로가 뒤에 남아야 한다"
    assert grounding.analyst_model == ctx.identity.model_name
    assert grounding.run_id == ctx.identity.run_id


def test_grounding_asks_the_supplier_with_the_frozen_run_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[Any] = []

    def supplier(binding: Any = None, **_kwargs: Any) -> None:
        seen.append(binding)

    monkeypatch.setattr(decision_routing, "runtime_decision_port", supplier)
    ctx = make_run_context()

    parts.build_agent_grounding(ctx=ctx, gateway=object())

    (binding,) = seen
    assert isinstance(binding, DecisionCallContext)
    assert binding.identity is ctx.identity
    assert binding.policy is ctx.policy
    assert binding.budget is ctx.control.token_budget


def test_grounding_takes_its_mode_from_the_environment_and_wires_the_recorder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    port = RecordingShadowPort(())
    monkeypatch.setattr(decision_routing, "runtime_decision_port", lambda *a, **k: port)

    default = parts.build_agent_grounding(ctx=make_run_context(), gateway=object())
    monkeypatch.setenv("STOREOS_DECISION_MODE", "on")
    live = parts.build_agent_grounding(ctx=make_run_context(), gateway=object())

    assert isinstance(default, DecisionGrounding) and isinstance(live, DecisionGrounding)
    assert default.mode is DecisionMode.SHADOW
    assert live.mode is DecisionMode.ON
    assert default.shadow is port


def test_an_explicit_decision_port_wins_over_the_default_supplier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(decision_routing, "runtime_decision_port", lambda *a, **k: None)
    port = ScriptedDecisionPort(())

    grounding = parts.build_agent_grounding(
        ctx=make_run_context(), gateway=object(), decisions=port
    )

    assert isinstance(grounding, DecisionGrounding)


# -- 업무 흐름 Decision 분기 (PLAN_72) ----------------------------------------
#
# 근거 대조는 shadow에서 답을 기록만 하고 기존 review 경로로 판단합니다. 반면 업무 흐름의 Decision
# 분기는 답으로 다음 단계를 고르므로 그 자체가 행동입니다. 따라서 shadow에서 포트를 주면 shadow의
# 약속(결과를 행동에 쓰지 않는다)이 깨집니다. 포트는 `on`에서만 공급하고, 그 밖에는 `None`이라
# 실행기가 결과를 보류합니다.


@pytest.mark.parametrize("mode", [None, "shadow", "off"])
def test_workflow_branches_get_no_decision_port_unless_the_mode_is_on(
    monkeypatch: pytest.MonkeyPatch, mode: str | None
) -> None:
    from src.infrastructure.composition import manager_agent

    if mode is not None:
        monkeypatch.setenv("STOREOS_DECISION_MODE", mode)
    port = ScriptedDecisionPort(())
    monkeypatch.setattr(decision_routing, "runtime_decision_port", lambda *a, **k: port)

    assert manager_agent._workflow_decisions(make_run_context()) is None


def test_workflow_branches_in_on_mode_ask_the_supplier_with_the_frozen_run_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.infrastructure.composition import manager_agent

    monkeypatch.setenv("STOREOS_DECISION_MODE", "on")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    port = ScriptedDecisionPort(())
    seen: list[Any] = []

    def supplier(binding: Any = None, **_kwargs: Any) -> ScriptedDecisionPort:
        seen.append(binding)
        return port

    monkeypatch.setattr(decision_routing, "runtime_decision_port", supplier)
    ctx = make_run_context()

    assert manager_agent._workflow_decisions(ctx) is port
    (binding,) = seen
    assert isinstance(binding, DecisionCallContext)
    assert binding.identity is ctx.identity
    assert binding.budget is ctx.control.token_budget


# 점주 안내(PLAN_72 Phase 8)와 실행기의 보류는 같은 판단 함수를 읽습니다. 따라서 안내 없이
# 보류되거나, 안내했는데 실제로는 Decision이 실행되는 경우가 생기지 않습니다.


@pytest.mark.parametrize(
    ("mode", "key", "expected"),
    [
        ("on", "sk-test", True),
        ("on", "", False),
        ("shadow", "sk-test", False),
        (None, "sk-test", False),
        ("off", "sk-test", False),
    ],
)
def test_workflow_decisions_are_available_only_in_on_mode_with_a_key(
    mode: str | None, key: str, expected: bool
) -> None:
    env = {"OPENAI_API_KEY": key} if key else {}
    if mode is not None:
        env["STOREOS_DECISION_MODE"] = mode

    assert decision_routing.workflow_decisions_available(env) is expected


def test_workflow_branches_without_a_key_get_no_port_even_in_on_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.infrastructure.composition import manager_agent

    monkeypatch.setenv("STOREOS_DECISION_MODE", "on")
    asked: list[Any] = []
    monkeypatch.setattr(
        decision_routing, "runtime_decision_port", lambda *a, **k: asked.append(a) or object()
    )

    assert manager_agent._workflow_decisions(make_run_context()) is None
    assert asked == []


def test_the_workflow_screen_and_chat_read_the_same_decision_predicate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from src.infrastructure.composition import manager_agent

    monkeypatch.setenv("MANAGER_CONVERSATIONS_ENABLED", "1")
    monkeypatch.setenv("MANAGER_RETENTION_POLICY_REF", "retention-test")
    monkeypatch.setenv("MANAGER_RETENTION_SECONDS", "3600")
    monkeypatch.setenv("MANAGER_MESSAGE_MAINTENANCE_DSN", "postgresql://maintenance")
    monkeypatch.setattr(config, "state_db_dsn", lambda: "postgresql://state")
    processing = SimpleNamespace(_connect=lambda: None)
    wakeups = SimpleNamespace(_inputs=SimpleNamespace(_processing=processing))

    screen = parts.build_store_workflows_service()
    chat = manager_agent._workflow_commands(wakeups, lambda: None)

    assert screen.decision_available is decision_routing.workflow_decisions_available
    assert chat._decision_available is decision_routing.workflow_decisions_available
    assert chat._engine._decisions is manager_agent._workflow_decisions


# -- 임계값 한 곳 ------------------------------------------------------------


def test_thresholds_default_to_the_single_definition() -> None:
    assert decision_routing.decision_thresholds({}) == DEFAULT_DECISION_THRESHOLDS


def test_thresholds_can_be_tuned_by_environment_without_code_changes() -> None:
    tuned = decision_routing.decision_thresholds(
        {
            "STOREOS_DECISION_GROUNDING_ACCEPT_MIN": "0.97",
            "STOREOS_DECISION_GROUNDING_REJECT_MAX": "0.1",
            "STOREOS_DECISION_INTENT_ACCEPT_MIN": "0.9",
        }
    )

    assert tuned.grounding_accept_min == 0.97
    assert tuned.grounding_reject_max == 0.1
    assert tuned.intent_accept_min == 0.9
    assert tuned.grounding_timeout_s == DEFAULT_DECISION_THRESHOLDS.grounding_timeout_s


def test_a_bad_environment_value_fails_fast_instead_of_loosening_the_gate() -> None:
    with pytest.raises(InvalidValue):
        decision_routing.decision_thresholds({"STOREOS_DECISION_GROUNDING_ACCEPT_MIN": "1.5"})
    with pytest.raises(InvalidValue):
        decision_routing.decision_thresholds(
            {
                "STOREOS_DECISION_GROUNDING_ACCEPT_MIN": "0.4",
                "STOREOS_DECISION_GROUNDING_REJECT_MAX": "0.6",
            }
        )
