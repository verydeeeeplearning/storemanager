"""Decision 정책 허용 - 얼린 정책 스냅샷에 모델과 provider 허용이 실제로 들어가는가 (P71-DMW).

dm1 위험 2번: `decision` 라우트는 호출한 정책의 `allowed_models`에 `gpt-6-luna`가,
`provider_allowlist`에 `openai`가 있을 때만 열립니다. 이 허용이 없으면 어댑터를 아무리 잘 꽂아도
모든 호출이 호출 전에 차단됩니다. 허용은 정책 공급자(`build_runtime_policy_provider`)에서 한 번만
더하고, Decision을 쓰지 않는 배포(키 없음, 모드 off)에서는 스냅샷이 전혀 바뀌지 않아야 합니다.

테넌트 정책 행(`tenant_policies.allowed_models`)은 바꾸지 않습니다. 허용은 얼리는 시점에 스냅샷에만
더해지므로 SQL 변경이 없습니다.
"""

from __future__ import annotations

from typing import Any

import pytest
from psycopg.types.json import Jsonb
from src.domain.value_objects.decision import DECISION_MODEL, DECISION_PROVIDER, PredicateAnswer
from src.infrastructure.composition import decision_routing
from src.infrastructure.composition.runtime import build_runtime_policy_provider
from src.infrastructure.kernel.policy_hook import StaticToolRegistry
from src.infrastructure.model.decision_gateway import DecisionModelGateway
from src.infrastructure.model.runtime_decision_port import (
    DecisionCallContext,
    GatewayRuntimeDecisionPort,
)

from test.builders import make_identity
from test.support import decision_kit as kit

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("OPENAI_API_KEY", "STOREOS_DECISION_MODE"):
        monkeypatch.delenv(name, raising=False)
    decision_routing.reset_runtime_decision_state()


@pytest.fixture
def tenant_policy(seed_tenants: dict[str, str], pg_admin: Any) -> tuple[str, Any]:
    tenant = seed_tenants["tenant_a"]
    pg_admin.execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%s)",
        (tenant, Jsonb(["deepseek-chat"]), Jsonb([])),
    )
    identity = make_identity(tenant_id=tenant, model_name="deepseek-chat")
    return tenant, identity


def _snapshot(app_conn_factory: Any, identity: Any) -> Any:
    provider = build_runtime_policy_provider(app_conn_factory, registry=StaticToolRegistry())
    return provider.platform_snapshot_for(identity, purpose="assistant_query")


def test_the_frozen_policy_admits_the_decision_model_when_the_decision_is_enabled(
    tenant_policy: tuple[str, Any], app_conn_factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, identity = tenant_policy
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    snapshot = _snapshot(app_conn_factory, identity)

    assert DECISION_MODEL in snapshot.allowed_models
    assert DECISION_PROVIDER in snapshot.provider_allowlist
    assert snapshot.allowed_models[0] == "deepseek-chat", "테넌트 모델이 앞에 그대로 남는다"
    assert snapshot.provider_allowlist[0] == "deepseek", "첫 provider 는 review 슬롯의 기준이다"


def test_the_policy_gets_no_decision_model_without_a_key(
    tenant_policy: tuple[str, Any], app_conn_factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """키가 없으면 모드가 기본값(shadow)이어도 스냅샷은 Decision 이 없던 때와 같다."""
    _, identity = tenant_policy
    default_mode = _snapshot(app_conn_factory, identity)
    monkeypatch.setenv("STOREOS_DECISION_MODE", "off")
    mode_off = _snapshot(app_conn_factory, identity)

    assert DECISION_MODEL not in default_mode.allowed_models
    assert mode_off.snapshot_hash == default_mode.snapshot_hash
    assert mode_off.allowed_models == default_mode.allowed_models


def test_the_mode_off_removes_exactly_the_model_grant(
    tenant_policy: tuple[str, Any], app_conn_factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """같은 키로 모드만 바꾸면 스냅샷은 Decision 모델 허용 하나만 달라지고, 그 차이는 해시에 든다.

    OpenAI 키가 있으면 임베딩 provider 로 `openai` 가 이미 허용 목록에 있다. 그래서 Decision 에서
    실제로 부족했던 것은 모델 허용이다.
    """
    _, identity = tenant_policy
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("STOREOS_DECISION_MODE", "off")
    mode_off = _snapshot(app_conn_factory, identity)
    monkeypatch.setenv("STOREOS_DECISION_MODE", "shadow")
    granted = _snapshot(app_conn_factory, identity)

    assert DECISION_MODEL not in mode_off.allowed_models
    assert granted.allowed_models == (*mode_off.allowed_models, DECISION_MODEL)
    assert granted.provider_allowlist == mode_off.provider_allowlist
    assert granted.snapshot_hash != mode_off.snapshot_hash, (
        "허용이 해시 밖에 있으면, 허용이 바뀌었는데 얼린 정책이 같은 것으로 보인다"
    )


def test_a_tenant_that_already_lists_the_model_does_not_get_it_twice(
    seed_tenants: dict[str, str],
    pg_admin: Any,
    app_conn_factory: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant = seed_tenants["tenant_a"]
    pg_admin.execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%s)",
        (tenant, Jsonb(["deepseek-chat", DECISION_MODEL]), Jsonb([])),
    )
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    identity = make_identity(tenant_id=tenant, model_name="deepseek-chat")
    snapshot = _snapshot(app_conn_factory, identity)

    assert snapshot.allowed_models.count(DECISION_MODEL) == 1


def test_a_call_over_the_frozen_policy_reaches_the_provider(
    tenant_policy: tuple[str, Any], app_conn_factory: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """어댑터와 실제 게이트웨이와 얼린 정책을 한 줄로 이으면 호출 전 차단 없이 답이 나온다."""
    _, identity = tenant_policy
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    snapshot = _snapshot(app_conn_factory, identity)
    provider = kit.ScriptedProvider(kit.provider_decision((PredicateAnswer("q_pred", 0.88),)))
    gateway = DecisionModelGateway(provider=provider, max_attempts=1, sleep=kit.Sleeper())
    port = GatewayRuntimeDecisionPort(
        gateway,
        DecisionCallContext(identity=identity, policy=snapshot, budget=kit.budget()),
    )
    from src.domain.interfaces.ports.runtime_decision import DecisionQuestion

    answers = port.decide(
        input="질문 문장",
        questions=(DecisionQuestion(kind="predicate", name="q_pred", instructions="참인가"),),
        purpose="assistant_query",
        request_id="req-grant-1",
        timeout_s=3.0,
    )

    assert [a.probability for a in answers] == [0.88]
    assert len(provider.calls) == 1
