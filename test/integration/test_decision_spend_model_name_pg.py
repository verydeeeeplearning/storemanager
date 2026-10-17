"""Decision 호출의 지출 행이 `gpt-6-luna`로 남는가 (P71-DSHADOW, dmw 위험 6).

`PostgresRunlessSpendLedger`는 월 예산 원장(`tenant_monthly_model_budget_reservations`)에
예약 행을 만들 때 `request.identity.model_name`을 적었다. 텍스트 호출에서는 맞지만 Decision
호출은 판정 모델이 아니라 `gpt-6-luna`로 비용이 나간다. 금액은 맞고 모델별 분해만 틀렸다.
이 시험은 실제 게이트웨이, 실제 원장, 실제 PG를 한 줄로 이어 확인한다.
월 예산 입장(합계와 상한 비교)은 이름과 무관하게 같아야 한다.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from psycopg.types.json import Jsonb
from src.domain.interfaces.ports.runtime_decision import DecisionQuestion
from src.domain.value_objects.decision import DECISION_MODEL, PredicateAnswer
from src.infrastructure.model.decision_gateway import DecisionModelGateway
from src.infrastructure.model.runtime_decision_port import (
    DecisionCallContext,
    DecisionUnavailable,
    GatewayRuntimeDecisionPort,
)
from src.infrastructure.model.spend_ledger import PostgresRunlessSpendLedger

from test.builders import make_identity, make_model_request, make_policy
from test.support import decision_kit as kit

pytestmark = pytest.mark.integration

_QUESTION = DecisionQuestion(kind="predicate", name="q_pred", instructions="참인가")
_TEXT_MODEL = kit.TEXT_MODEL


def _insert_policy(pg_admin: Any, tenant_id: str, cap: int) -> None:
    pg_admin.execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,%s,100,%s,%s)",
        (tenant_id, cap, Jsonb([_TEXT_MODEL, DECISION_MODEL]), Jsonb([])),
    )


def _port(app_conn_factory: Any, tenant_id: str) -> tuple[GatewayRuntimeDecisionPort, Any]:
    provider = kit.ScriptedProvider(kit.provider_decision((PredicateAnswer("q_pred", 0.9),)))
    gateway = DecisionModelGateway(
        provider=provider,
        budget_ledger=PostgresRunlessSpendLedger(app_conn_factory),
        max_attempts=1,
        sleep=kit.Sleeper(),
    )
    context = DecisionCallContext(
        identity=kit.identity(tenant_id=tenant_id),
        policy=kit.policy(tenant_id=tenant_id),
        budget=kit.budget(),
    )
    return GatewayRuntimeDecisionPort(gateway, context), gateway


def _decide(port: GatewayRuntimeDecisionPort, request_id: str) -> None:
    port.decide(
        input="질문 문장입니다.",
        questions=(_QUESTION,),
        purpose="assistant_query",
        request_id=request_id,
        timeout_s=3.0,
    )


def _monthly(pg_admin: Any, tenant_id: str, request_id: str) -> dict[str, Any]:
    row = pg_admin.execute(
        "SELECT model_name,status,source,reserved_cost_krw,actual_cost_krw,actual_input_tokens "
        "FROM tenant_monthly_model_budget_reservations WHERE tenant_id=%s AND request_id=%s",
        (tenant_id, request_id),
    ).fetchone()
    assert row is not None, "월 예산 예약 행이 없다"
    return dict(row)


def _monthly_total(pg_admin: Any, tenant_id: str) -> int:
    row = pg_admin.execute(
        "SELECT COALESCE(sum(reserved_cost_krw),0)::bigint AS total "
        "FROM tenant_monthly_model_budget_reservations WHERE tenant_id=%s",
        (tenant_id,),
    ).fetchone()
    return int(row["total"])


def test_a_decision_call_is_booked_under_the_decision_model_in_both_spend_tables(
    seed_tenants: dict[str, str], pg_admin: Any, app_conn_factory: Any
) -> None:
    tenant = seed_tenants["tenant_a"]
    _insert_policy(pg_admin, tenant, 100_000)
    port, gateway = _port(app_conn_factory, tenant)

    _decide(port, "dshadow-cost-1")

    monthly = _monthly(pg_admin, tenant, "dshadow-cost-1")
    assert monthly["model_name"] == DECISION_MODEL
    assert monthly["status"] == "settled"
    assert monthly["source"] == "runless"
    spend = pg_admin.execute(
        "SELECT model_name,input_tokens,cost_krw FROM model_spend_events "
        "WHERE tenant_id=%s AND request_id=%s",
        (tenant, "dshadow-cost-1"),
    ).fetchone()
    assert spend["model_name"] == DECISION_MODEL
    assert int(spend["cost_krw"]) == int(monthly["actual_cost_krw"]) > 0
    answered = next(e for e in gateway.audit if e["event"] == "decision")
    assert answered["model_name"] == DECISION_MODEL


def test_the_booking_name_does_not_change_the_monthly_total_or_the_cap_boundary(
    seed_tenants: dict[str, str], pg_admin: Any, app_conn_factory: Any
) -> None:
    tenant_a, tenant_b = seed_tenants["tenant_a"], seed_tenants["tenant_b"]
    _insert_policy(pg_admin, tenant_a, 100_000)
    port_a, gateway_a = _port(app_conn_factory, tenant_a)
    _decide(port_a, "dshadow-total-1")
    answered = next(e for e in gateway_a.audit if e["event"] == "decision")
    reserved = int(answered["reserved_cost_krw"])
    assert reserved > 0
    assert _monthly_total(pg_admin, tenant_a) == reserved, "월 합계는 예약 금액 그대로다"

    # 상한이 예약 금액보다 1 작으면 입장이 막히고, 같으면 열린다. 이름이 바뀌어도 같은 경계다.
    _insert_policy(pg_admin, tenant_b, reserved - 1)
    port_b, _ = _port(app_conn_factory, tenant_b)
    with pytest.raises(DecisionUnavailable) as blocked:
        _decide(port_b, "dshadow-total-2")
    assert blocked.value.status == "blocked"
    assert "monthly" in blocked.value.reason
    assert _monthly_total(pg_admin, tenant_b) == 0

    pg_admin.execute(
        "UPDATE tenant_policies SET monthly_model_budget_krw=%s WHERE tenant_id=%s",
        (reserved, tenant_b),
    )
    _decide(port_b, "dshadow-total-3")
    assert _monthly_total(pg_admin, tenant_b) == reserved


def test_the_same_request_is_still_recognised_as_a_duplicate(
    seed_tenants: dict[str, str], pg_admin: Any, app_conn_factory: Any
) -> None:
    """예약 행의 이름이 바뀌어도 같은 요청의 재시도는 중복으로 막혀 이중 예약이 없다.

    두 번째 호출은 새 게이트웨이(재시작 뒤와 같다)로 보내서, 프로세스 메모리가 아니라 월 예산 표의
    중복 판정이 막는지 확인한다. 그 판정은 모델 이름까지 비교한다.
    """
    tenant = seed_tenants["tenant_a"]
    _insert_policy(pg_admin, tenant, 100_000)
    first, _ = _port(app_conn_factory, tenant)
    _decide(first, "dshadow-dup-1")
    total = _monthly_total(pg_admin, tenant)
    restarted, _ = _port(app_conn_factory, tenant)

    with pytest.raises(DecisionUnavailable) as duplicate:
        _decide(restarted, "dshadow-dup-1")

    assert "already reserved" in duplicate.value.reason

    assert _monthly_total(pg_admin, tenant) == total


def test_a_text_call_is_still_booked_under_the_identity_model(
    seed_tenants: dict[str, str], pg_admin: Any, app_conn_factory: Any
) -> None:
    """바꾼 것은 decision 라우트뿐이다. 텍스트 호출의 기록은 그대로다."""
    tenant = seed_tenants["tenant_a"]
    _insert_policy(pg_admin, tenant, 100_000)
    identity = make_identity(tenant_id=tenant, model_name=_TEXT_MODEL)
    request = replace(
        make_model_request(request_id="dshadow-text-1", identity=identity),
        model_route="identity",
    )

    result = PostgresRunlessSpendLedger(app_conn_factory).reserve(
        request,
        make_policy(tenant_id=tenant, allowed_models=(_TEXT_MODEL,)),
        kit.budget(),
        estimator_version="dshadow-v1",
        estimated_input_tokens=10,
        reserved_output_tokens=10,
        reserved_cost_krw=5,
    )

    assert result.allowed, result.reason
    assert _monthly(pg_admin, tenant, "dshadow-text-1")["model_name"] == _TEXT_MODEL
