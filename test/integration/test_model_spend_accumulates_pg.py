"""대화 1회의 비용이 **이번 달 사용액으로 되읽힌다** — 실 Postgres (PLAN_60 P5.3).

## 🔴 무엇이 비어 있었나

`monthly_model_budget_krw` 는 이름이 월간인데 쓰임은 **호출당 상한**뿐이었고, 테넌트의
기간 지출을 합산하는 질의가 **0건**이었다. 대시보드 응답의 `model_budget_usage_krw` 는
**하드코딩된 `None`** 이었고 그 블록을 읽는 **화면도 없었다** — 둘이 동시에 비어 있었다.

## 🔒 왜 게이트웨이를 통과시키나 — 원장을 직접 부르면 안 되는 이유

이 파일의 첫 판은 `ledger.settle(...)` 을 손으로 불렀다. 그러면 **production 이 실제로
지나는 순서**(reserve → provider → settle)를 건너뛰고, 무엇보다 *"조립이 이 원장을
게이트웨이에 실제로 꽂았는가"* 를 못 본다. 실제로 그 자리에 결함이 있었다 —
`build_model_gateway(budget_ledger=…)` 가 `conn_factory` 없이 불리면 인자를 **조용히
버렸다**(실측 2026-08-29, [[wiring-exists-vs-wiring-runs]]).

## 🔒 왜 되읽기까지 가나

*"행이 생긴다"* 로 끝내면 절반이다. 이 파일은 **원장에 쓰고** **대시보드가 그것을 합산해
돌려주는지**까지 간다 — 원천이 둘(run 있음·없음)이라 하나만 세는 결함이 실재할 수 있고,
그 증상은 오류가 아니라 *"아직 여유가 있다"* 로 보이는 **작은 숫자**다.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from src.domain.interfaces.ports import ModelDecision, PrivacyDecision, TokenBudget
from src.domain.services.model_pricing import estimate_cost_krw
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.model.spend_ledger import PostgresRunlessSpendLedger

from test.builders import make_model_request, make_model_usage, make_policy

pytestmark = pytest.mark.integration

_ACTOR = "00000000-0000-4000-8000-00000000dead"
_MODEL = "claude"
#: 대화 한 번의 사용량. 호출당 상한(아래 `_BUDGET`) 안쪽이라 EXECUTE 로 끝난다.
_CHAT_TOKENS = (40_000, 900)
#: run 경로의 사용량. 🔒 대화 쪽과 **다른 금액**이어야 한다 — 같으면 합이 맞아도
#: 한쪽을 두 번 센 것과 구별되지 않는다.
_RUN_TOKENS = (12_000, 300)
_RUN_CAPS = {
    "max_turns": 8,
    "step_budget": 40,
    "max_input_tokens": 100_000,
    "max_output_tokens": 2_000,
    "max_cost_krw": 1_000,
    "max_no_progress_turns": 3,
    "max_repeated_tool_calls": 4,
}
_RUN_BUDGET = TokenBudget(max_input_tokens=100_000, max_output_tokens=2_000, max_cost_krw=1_000)

_BUDGET = TokenBudget(max_input_tokens=100_000, max_output_tokens=2_000, max_cost_krw=1_000)
#: 조립 테스트가 정책 allowlist 에 넣는 모델 — 실제로 부르지는 않는다.
_ASSISTANT_MODEL = "deepseek-v4-flash"
#: 모델을 **실제로 부른** 결정들. `internal` 분류는 리댁션을 거쳐 실행되므로 둘 다 맞다 —
#: 여기서 `EXECUTE` 하나만 받으면 제품이 옳은데 테스트가 빨개진다.
_RAN = (ModelDecision.EXECUTE, ModelDecision.REDACT_AND_EXECUTE)


def _app_dsn() -> str:
    from test.conftest import _APP_DSN

    return _APP_DSN


def _chat_cost() -> int:
    return estimate_cost_krw(_MODEL, *_CHAT_TOKENS)


def _run_cost() -> int:
    return estimate_cost_krw(_MODEL, *_RUN_TOKENS)


def _privacy(request_id: str) -> PrivacyDecision:
    return PrivacyDecision(
        decision_id=f"pd-{request_id}",
        request_id=request_id,
        purpose="assistant_query",
        data_class="internal",
        allowed_provider_transfer=True,
        redaction_profile="default",
        trace_policy="metrics_only",
        legal_basis="contract",
        consent_refs=(),
        policy_version="pv1",
        data_classification_row_id="DCM-001",
        data_classification_policy_ref="dc1",
    )


def _ask(ledger: Any, tenant_id: str, request_id: str) -> Any:
    """대화 한 번 — production 과 같은 게이트웨이·같은 순서로 통과시킨다.

    🔒 `graph_runs` 행을 만들지 **않는다**. 그것이 이 표가 따로 있는 이유다 — 질문마다
       run 을 만들면 브리핑의 *"자동 처리 중"* 이 질문 수만큼 올라간다.
    """
    gateway = StaticModelGateway(
        provider=lambda _payload: (
            "out:1",
            make_model_usage(
                model_name=_MODEL,
                input_tokens=_CHAT_TOKENS[0],
                output_tokens=_CHAT_TOKENS[1],
            ),
        ),
        provider_name="anthropic",
        model_name=_MODEL,
        budget_ledger=ledger,
    )
    request = make_model_request(
        request_id=request_id,
        purpose="assistant_query",
        raw_payload={"prompt": "오늘 뭐 해야 하나요"},
        privacy_decision=_privacy(request_id),
        identity=_identity(tenant_id),
    )
    return gateway.complete(request, make_policy(tenant_id=tenant_id), _BUDGET)


def _identity(tenant_id: str) -> Any:
    from test.builders import make_identity

    return make_identity(tenant_id=tenant_id, actor_id=_ACTOR, actor_role="owner")


def _spend_rows(pg_admin: Any, tenant_id: str) -> list[dict[str, Any]]:
    return [
        dict(row)
        for row in pg_admin.execute(
            "SELECT request_id, purpose, model_name, input_tokens, output_tokens, cost_krw "
            "FROM model_spend_events WHERE tenant_id=%s ORDER BY request_id",
            (tenant_id,),
        ).fetchall()
    ]


def test_a_runless_call_lands_in_the_spend_ledger(seed_tenants, pg_admin, app_conn_factory) -> None:
    tenant_id = seed_tenants["tenant_a"]

    result = _ask(PostgresRunlessSpendLedger(app_conn_factory), tenant_id, "req-1")

    assert result.decision in _RAN, result.reason
    rows = _spend_rows(pg_admin, tenant_id)
    assert len(rows) == 1
    assert rows[0]["cost_krw"] == _chat_cost()
    assert rows[0]["purpose"] == "assistant_query"
    assert rows[0]["input_tokens"] == _CHAT_TOKENS[0]
    # 🔒 run 을 만들지 않고 지출을 남겼다 — 이 표가 따로 있는 이유가 여기서 확인된다.
    runs = pg_admin.execute(
        "SELECT count(*) AS n FROM graph_runs WHERE tenant_id=%s", (tenant_id,)
    ).fetchone()
    assert runs["n"] == 0, "대화 한 번이 run 행을 만들었다 — 브리핑의 '자동 처리 중'이 오른다"


def test_the_same_request_settled_twice_does_not_double_the_spend(
    seed_tenants, pg_admin, app_conn_factory
) -> None:
    """🔒 재시도가 지출을 두 배로 만들지 않는다 — 멱등은 규율이 아니라 **제약**이다.

    ⚠️ 게이트웨이를 두 번 태우지 않고 원장을 두 번 부른다 — 같은 `request_id` 의 두 번째
       `reserve` 는 in-memory 원장이 *중복*으로 거절하므로(그것이 옳다) 게이트웨이 경로로는
       DB 제약에 닿지 못한다. 재시도가 새 프로세스에서 일어나는 실제 모양이 이쪽이다.
    """

    tenant_id = seed_tenants["tenant_a"]

    _ask(PostgresRunlessSpendLedger(app_conn_factory), tenant_id, "req-dupe")
    _ask(PostgresRunlessSpendLedger(app_conn_factory), tenant_id, "req-dupe")

    rows = _spend_rows(pg_admin, tenant_id)
    assert len(rows) == 1, "같은 요청이 두 번 기록됐다"


def test_settlement_failure_is_swallowed_but_not_silent(
    seed_tenants, app_conn_factory, caplog
) -> None:
    """🔴 **돈은 이미 나갔다.** provider 호출이 끝난 뒤라 비용은 이미 발생했고, 여기서

    예외를 올리면 사용자는 답을 못 받는데 요금은 청구된다. 그래서 삼키되 **조용하지 않게** —
    대가는 대시보드의 이번 달 사용액이 실제보다 작아지는 것이고, 그 사실은 로그에 남는다.

    🔒 실패는 지어내지 않는다: 존재하지 않는 테넌트로 부르면 FK 가 실제로 거부한다.
    """

    unknown_tenant = str(uuid4())

    with caplog.at_level("WARNING"):
        result = _ask(PostgresRunlessSpendLedger(app_conn_factory), unknown_tenant, "req-orphan")

    assert result.decision in _RAN, "정산 실패가 사용자의 답변을 삼켰다"
    assert any("모델 지출 기록 실패" in record.message for record in caplog.records), (
        "정산 실패가 완전히 조용하다 — 사용액이 조용히 작아진다"
    )


def test_one_tenants_spend_never_reaches_another(seed_tenants, pg_admin, app_conn_factory) -> None:
    """🔒 RLS 아래에서 쓴다 — 스코프가 빠지면 여기서 B 의 지출로 샌다."""

    _ask(PostgresRunlessSpendLedger(app_conn_factory), seed_tenants["tenant_a"], "req-a")

    assert _spend_rows(pg_admin, seed_tenants["tenant_b"]) == []


def test_the_assembled_assistant_gateway_holds_the_runless_ledger(
    seed_tenants, pg_admin, monkeypatch
) -> None:
    """🥇 **조립을 끝까지 돌려 본다** — 호출부와 빌더를 따로 확인하는 것으로는 부족했다.

    🔴 실제로 그 둘이 각각 옳은데 결과가 틀렸다(2026-08-29): 호출부는 `budget_ledger=` 를
       넘겼고 빌더는 그 인자를 받았지만, 대입이 `if conn_factory is not None:` 안에 있어
       **버려졌다**. 두 사실을 곱해서 결론을 내던 자리가 정확히 여기였다.

    ⚠️ 이 테스트는 조립만 본다 — 모델을 부르지 않으므로 키는 형식만 채운다.
    """

    from src.infrastructure import composition
    from src.infrastructure.model.spend_ledger import PostgresRunlessSpendLedger

    tenant_id = seed_tenants["tenant_a"]
    pg_admin.execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%s)",
        (tenant_id, f'["{_ASSISTANT_MODEL}"]', "[]"),
    )
    monkeypatch.setenv("DATABASE_URL", _app_dsn())
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-only-not-called")
    monkeypatch.setenv("DEEPSEEK_MODEL", _ASSISTANT_MODEL)

    try:
        context = composition.build_assistant_model_context(
            tenant_id=tenant_id, actor_id=_ACTOR, actor_role="owner", request_scope="assistant"
        )

        assert context is not None, "대화 문맥이 조립되지 않았다"
        gateway = context[0]
        assert isinstance(gateway.budget_ledger, PostgresRunlessSpendLedger), (
            f"조립된 원장이 {type(gateway.budget_ledger).__name__} 다 — 대화 지출이 "
            "어디에도 쌓이지 않는다(증상은 오류가 아니라 빈 표다)"
        )
    finally:
        # 🔒 조립이 **모듈 전역** 커넥션 풀을 만든다(DSN 하나에 풀 하나). 남겨 두면 이
        #    세션이 끝날 때까지 커넥션을 쥐고 있어 뒤 테스트의 TRUNCATE·DROP SCHEMA 와
        #    다툰다 — 그 증상은 이 파일이 아니라 **다른 파일**에서 나온다.
        composition.close_connection_pools()


def test_the_dashboard_reports_both_spend_sources_for_this_month(
    seed_tenants, pg_admin, app_conn_factory
) -> None:
    """🥇 **되읽기까지 간다.** 원천이 둘이라 하나만 세는 결함이 실재할 수 있고, 그 증상은

    오류가 아니라 *"아직 여유가 있다"* 로 보이는 작은 숫자다.
    """

    from src.application.use_cases.product_actions import ProductIdentity
    from src.infrastructure.api.dashboard import PostgresDashboardService

    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (gen_random_uuid(),%s,%s,%s,'owner','active')",
        (tenant_id, _ACTOR, store_id),
    )
    pg_admin.execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%s)",
        (tenant_id, '["deepseek-v4-flash"]', '["state_query"]'),
    )

    # ① run 없는 호출(대화)
    _ask(PostgresRunlessSpendLedger(app_conn_factory), tenant_id, "chat-1")

    # ② run 있는 호출 — 실제 run 원장으로 예약·정산한다.
    run_cost = _seed_settled_run_spend(app_conn_factory, tenant_id=tenant_id, store_id=store_id)
    assert run_cost != _chat_cost(), "두 원천의 금액이 같으면 합이 맞아도 아무것도 증명 못 한다"

    overview = PostgresDashboardService(app_conn_factory).overview(
        ProductIdentity(tenant_id, _ACTOR, "owner", store_id), store_id=store_id, run_limit=20
    )

    policy = overview["tenant_policy_quota"]
    assert policy["model_budget_usage_krw"] == _chat_cost() + run_cost, (
        f"두 원천의 합이 아니다: {policy['model_budget_usage_krw']} — "
        f"대화 {_chat_cost()} + run {run_cost} 여야 한다. 하나만 세면 조용히 작아진다"
    )
    assert policy["monthly_model_budget_krw"] == 100000


def _seed_settled_run_spend(app_conn_factory: Any, *, tenant_id: str, store_id: str) -> int:
    """run 경로의 정산 한 줄을 **production writer 로** 남기고 그 금액을 돌려준다.

    🔒 손으로 INSERT 하지 않는다. 두 번 시도해 두 번 다 막혔다 — `graph_runs` 는 v4
       delegation binding 을, `model_budget_reservations` 는 usage evidence 를 요구한다.
       그 모양을 테스트가 베껴 두면 계약이 바뀔 때 **여기만 조용히 낡는다**.
    """

    from dataclasses import replace

    from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
    from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger
    from src.infrastructure.persistence.tenant_scope import GucTenantScope

    from test.builders import make_identity

    scope = GucTenantScope(tenant_id)
    identity = make_identity(tenant_id=tenant_id, store_id=store_id, run_id=str(uuid4()))
    policy = make_policy(tenant_id=tenant_id, budget_caps=_RUN_CAPS)
    PostgresRunStateStore(app_conn_factory).create(identity, policy, scope)
    with app_conn_factory() as conn:
        scope.apply(conn)
        conn.execute(
            "UPDATE graph_runs SET lease_owner='spend-test', "
            "lease_expires_at=now() + interval '5 minutes' WHERE tenant_id=%s AND run_id=%s",
            (tenant_id, identity.run_id),
        )

    ledger = PostgresModelBudgetLedger(app_conn_factory)
    request = replace(
        make_model_request(request_id="run-1", identity=identity),
        lease_owner="spend-test",
        run_version=0,
    )
    reservation = ledger.reserve(
        request,
        policy,
        _RUN_BUDGET,
        estimator_version="utf8-json-bytes-v1",
        estimated_input_tokens=_RUN_TOKENS[0],
        reserved_output_tokens=_RUN_TOKENS[1],
        reserved_cost_krw=_run_cost(),
    )
    assert reservation.allowed, reservation.reason
    ledger.settle(
        request,
        make_model_usage(
            model_name=_MODEL, input_tokens=_RUN_TOKENS[0], output_tokens=_RUN_TOKENS[1]
        ),
    )
    return _run_cost()
