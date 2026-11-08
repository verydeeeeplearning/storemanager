"""`/tick` 에이전트 경로의 모델 예산이 worker 인스턴스를 건너 이어진다 (PLAN_70 Phase 4 · 4.1, 4.6).

실 Postgres 로 본다.

## 무엇을 재나

`build_tick_runtime` 을 두 번 조립한다. 조립 한 번은 worker 인스턴스 하나에 해당한다
(`min_instance_count = 0` 이라 승인 대기 뒤 재개되는 run 은 다른 인스턴스에서 도는 일이 흔하다).
첫 번째 조립의 게이트웨이로 모델을 한 번 부르고, 두 번째 조립의 게이트웨이로 같은 run 을 다시
부른다. 메모리 원장이면 두 번째 조립이 사용량 0에서 시작하므로 통과한다. durable 원장이면 첫 번째
호출의 정산액이 이어져 상한에 막힌다.

## 왜 `build_tick_runtime` 의 결과물을 쓰나

게이트웨이 빌더만 부르면 `build_tick_runtime` 이 그 빌더를 부르지 않아도 초록이다. 이 파일은 운영
조립이 에이전트 driver 에 넘기는 객체를 포착해서 쓴다. 공급자만 대역이고 나머지(라우터, 모델별
게이트웨이, 정책 검사, PG 원장, 감사 sink)는 운영 코드 그대로다.
"""

from __future__ import annotations

import uuid
from dataclasses import replace
from typing import Any

import psycopg
import pytest
from src.domain.agents.value_objects.ids import StoreId
from src.domain.errors import BudgetExhausted
from src.domain.interfaces.ports import ModelToolCall, TokenBudget
from src.infrastructure.agents.apps import build_patrol_agent
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.context import StoreOsContext
from src.infrastructure.agents.middleware.run_authority import RunAuthorityMiddleware
from src.infrastructure.agents.model_seam import GatewayBoundModelFactory, ModelCallBlocked
from src.infrastructure.agents.store_seam import PostgresTenantStore
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.runtime.tick import classify_run_failure

from test.builders import make_identity, make_model_usage, make_policy, make_run_context
from test.conftest import DB_TENANT_A

pytestmark = pytest.mark.integration

_MODEL = "deepseek-v4-flash"
_LEASE_OWNER = "tick-gateway-test"
#: 호출 한 번이 예약하는 출력 토큰은 `TokenBudget.max_output_tokens` 다(최악의 경우를 잡는다).
_PER_CALL = TokenBudget(max_input_tokens=100, max_output_tokens=100, max_cost_krw=100)
#: run 누적 상한. 첫 호출이 실제로 55 토큰을 쓰면 남은 45 토큰으로는 다음 예약 100 을 못 한다.
_RUN_CAPS = {
    "max_turns": 8,
    "step_budget": 40,
    "max_input_tokens": 100,
    "max_output_tokens": 100,
    "max_cost_krw": 100,
    "max_no_progress_turns": 3,
    "max_repeated_tool_calls": 4,
}
#: 월 예산 시험용. run 누적 상한을 넉넉히 두어 월 예산이 먼저 막는 모양을 만든다.
_WIDE_RUN_CAPS = {**_RUN_CAPS, "max_input_tokens": 100_000, "max_output_tokens": 100_000}
_ACTUAL_OUTPUT_TOKENS = 55


@pytest.fixture
def _seed(pg_admin: Any) -> None:
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))


@pytest.fixture
def _providers(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """공급자 호출 기록. 실제 DeepSeek 은 부르지 않는다."""
    calls: list[str] = []

    def fake_make_deepseek_provider(*, model: str, **_kwargs: Any) -> Any:
        def provider(_payload: Any) -> Any:
            calls.append(model)
            return "candidate", make_model_usage(
                model_name=model, input_tokens=5, output_tokens=_ACTUAL_OUTPUT_TOKENS
            )

        return provider

    monkeypatch.setattr(
        "src.infrastructure.model.deepseek_provider.make_deepseek_provider",
        fake_make_deepseek_provider,
    )
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-only-not-called")
    monkeypatch.setenv("DEEPSEEK_MODEL", _MODEL)
    monkeypatch.delenv("DEEPSEEK_ALLOWED_MODELS", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("STOREOS_APP_DSN", raising=False)
    return calls


def _assemble_tick_gateway(monkeypatch: pytest.MonkeyPatch, app_factory: Any) -> Any:
    """운영 조립(`build_tick_runtime`)이 에이전트 driver 에 넘기는 게이트웨이를 꺼낸다."""
    import src.infrastructure.composition as comp

    captured: dict[str, Any] = {}

    def _capture_driver(_app_factory: Any, **kwargs: Any) -> None:
        captured.update(kwargs)

    monkeypatch.setattr(comp.runtime, "_build_default_agent_driver", _capture_driver)
    monkeypatch.setattr(comp.runtime, "build_manager_message_runtime", lambda *_a, **_kw: None)
    runner = comp.build_tick_runtime(
        app_factory=app_factory,
        admin_factory=app_factory,
        dispatcher=lambda ref: ref,
        artifact_resolver=object(),  # type: ignore[arg-type]
        worker_id=f"tick-instance-{uuid.uuid4().hex[:8]}",
    )
    assert runner is not None
    assert "gateway" in captured, "driver 조립이 불리지 않았다 - 이 시험은 공허하다"
    return captured["gateway"]


def _start_run(app_conn_factory: Any, scope_a: Any, *, caps: dict[str, int]) -> Any:
    """run 하나를 만들고 lease 를 건 뒤, 그 run 의 `RunContext` 를 돌려준다."""
    run_id = str(uuid.uuid4())
    # `audit_log.actor_id` 는 uuid 열이다. 운영 run 의 actor 는 점주나 서비스 주체의 uuid 라서 같은
    # 모양으로 맞춘다(기본 픽스처 값 'actor-1' 은 감사 행이 거부된다).
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        run_id=run_id,
        model_name=_MODEL,
        actor_id="00000000-0000-4000-8000-0000000000aa",
    )
    policy = make_policy(
        tenant_id=DB_TENANT_A,
        budget_caps=caps,
        allowed_models=(_MODEL,),
        provider_allowlist=("deepseek", "openai"),
    )
    PostgresRunStateStore(app_conn_factory).create(identity, policy, scope_a)
    with app_conn_factory() as conn:
        scope_a.apply(conn)
        conn.execute(
            "UPDATE graph_runs SET lease_owner=%s, "
            "lease_expires_at=now() + interval '5 minutes' WHERE tenant_id=%s AND run_id=%s",
            (_LEASE_OWNER, identity.tenant_id, identity.run_id),
        )
    base = make_run_context(lease_owner=_LEASE_OWNER, run_version=0)
    return replace(
        base,
        identity=identity,
        policy=policy,
        control=replace(base.control, token_budget=_PER_CALL),
    )


def _call(ctx: Any, gateway: Any) -> Any:
    return GatewayBoundModelFactory(ctx, gateway)(_MODEL).invoke("hi")


def test_second_tick_assembly_is_stopped_by_the_first_assemblys_spend(
    _seed: None,
    _providers: list[str],
    app_conn_factory: Any,
    scope_a: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """🥇 worker 인스턴스가 바뀌어도 같은 run 의 누적 사용량이 이어진다."""
    ctx = _start_run(app_conn_factory, scope_a, caps=_RUN_CAPS)
    first_instance = _assemble_tick_gateway(monkeypatch, app_conn_factory)
    second_instance = _assemble_tick_gateway(monkeypatch, app_conn_factory)
    assert first_instance is not second_instance

    assert _call(ctx, first_instance).content == "candidate"
    assert _providers == [_MODEL]

    with pytest.raises(ModelCallBlocked, match="remaining model budget exhausted"):
        _call(ctx, second_instance)
    assert _providers == [_MODEL], "상한에 막힌 호출이 공급자까지 갔다"


def test_tick_model_call_counts_against_the_tenant_month(
    _seed: None,
    _providers: list[str],
    pg_admin: Any,
    app_conn_factory: Any,
    scope_a: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """🔒 테넌트 월 예산이 `/tick` 에이전트 경로에서도 집행된다.

    기본 정책의 run 누적 비용 상한은 사실상 없다(`UNCAPPED_COST_KRW`). 그래서 실질적인 벽은 월
    예산 하나이고, 메모리 원장은 그 벽을 보지 않는다. 월 예산이 1원이면 호출 한 번(1원)까지만
    통과한다.
    """
    pg_admin.execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,1,100,%s,%s)",
        (DB_TENANT_A, f'["{_MODEL}"]', "[]"),
    )
    ctx = _start_run(app_conn_factory, scope_a, caps=_WIDE_RUN_CAPS)
    gateway = _assemble_tick_gateway(monkeypatch, app_conn_factory)

    assert _call(ctx, gateway).content == "candidate"
    rows = pg_admin.execute(
        "SELECT count(*) AS n, count(*) FILTER (WHERE source='run') AS runs "
        "FROM tenant_monthly_model_budget_reservations WHERE tenant_id=%s",
        (DB_TENANT_A,),
    ).fetchone()
    assert rows == {"n": 1, "runs": 1}, f"월 예산 예약이 run 원천으로 남지 않았다: {rows}"

    with pytest.raises(BudgetExhausted, match="tenant monthly model budget exhausted") as blocked:
        _call(ctx, gateway)
    assert _providers == [_MODEL]
    failure = classify_run_failure(blocked.value)
    assert failure.failure_class == "budget_exhausted" and not failure.retryable
    disposition = PostgresRunQueue(app_conn_factory).record_failure(
        ctx.identity.run_id,
        scope_a,
        worker_id=_LEASE_OWNER,
        run_version=ctx.run_version,
        failure=failure,
    )
    assert disposition is not None and disposition.terminal
    row = pg_admin.execute(
        "SELECT status,termination_reason,last_failure FROM graph_runs WHERE run_id=%s",
        (ctx.identity.run_id,),
    ).fetchone()
    assert row["status"] == row["termination_reason"] == "budget_exhausted"
    assert row["last_failure"]["failure_class"] == "budget_exhausted"
    assert _providers == [_MODEL]


def test_tick_model_calls_leave_audit_rows(
    _seed: None,
    _providers: list[str],
    pg_admin: Any,
    app_conn_factory: Any,
    scope_a: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """모델 호출 감사(`audit_log`)가 `/tick` 에이전트 경로에서도 남는다."""
    ctx = _start_run(app_conn_factory, scope_a, caps=_RUN_CAPS)
    gateway = _assemble_tick_gateway(monkeypatch, app_conn_factory)

    assert _call(ctx, gateway).content == "candidate"

    actions = {
        row["action"]
        for row in pg_admin.execute(
            "SELECT action FROM audit_log WHERE tenant_id=%s AND action LIKE 'model_gateway.%%'",
            (DB_TENANT_A,),
        ).fetchall()
    }
    assert actions, "모델 호출이 audit_log 에 한 줄도 남지 않았다"


def test_ledger_outage_blocks_the_provider_call(
    _seed: None,
    _providers: list[str],
    app_conn_factory: Any,
    scope_a: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """🔒 원장에 닿지 못하면 공급자를 부르지 않는다 (fail-closed).

    메모리 원장으로 대체하는 경로가 있으면 이 시험은 빨개진다. 현재 동작은 DB 예외가 게이트웨이를
    그대로 통과해 호출자에게 올라가는 것이다(`ModelCallBlocked` 로 통일하는 것은 별도 결정).
    """
    ctx = _start_run(app_conn_factory, scope_a, caps=_RUN_CAPS)
    outage = {"down": False}

    def flaky_factory() -> Any:
        if outage["down"]:
            raise psycopg.OperationalError("ledger database unreachable")
        return app_conn_factory()

    gateway = _assemble_tick_gateway(monkeypatch, flaky_factory)
    outage["down"] = True

    with pytest.raises(Exception, match="ledger database unreachable"):
        _call(ctx, gateway)
    assert _providers == [], "원장 장애 중에 공급자 호출이 나갔다"


@pytest.mark.parametrize(
    ("output_cap", "expected_calls"),
    [(150, 1), (200, 2), (300, 3)],
    ids=["parent-spend-blocks-child", "child-spend-blocks-parent", "shared-ledger"],
)
def test_subagent_calls_share_the_parent_runs_durable_budget(
    _seed: None,
    _providers: list[str],
    pg_admin: Any,
    app_conn_factory: Any,
    scope_a: Any,
    monkeypatch: pytest.MonkeyPatch,
    output_cap: int,
    expected_calls: int,
) -> None:
    """실 task → 운영 analyst → 부모 복귀의 모든 호출이 같은 run 원장에 정산된다."""
    from src.infrastructure.composition.runtime import build_agent_subagents

    calls: list[str] = []

    def make_provider(*, model: str, **_kwargs: Any) -> Any:
        def provider(payload: Any) -> Any:
            index = len(calls)
            names = {schema["function"]["name"] for schema in payload.get("tools", [])}
            calls.append("parent" if "task" in names else "analyst")
            usage = make_model_usage(
                model_name=model, input_tokens=5, output_tokens=_ACTUAL_OUTPUT_TOKENS
            )
            if index == 0:
                return (
                    "",
                    usage,
                    (
                        ModelToolCall(
                            name="task",
                            arguments={"description": "매장 정보 조사", "subagent_type": "analyst"},
                            call_id="budget-task-1",
                        ),
                    ),
                )
            return "candidate" if index == 1 else "done", usage

        return provider

    monkeypatch.setattr(
        "src.infrastructure.model.deepseek_provider.make_deepseek_provider", make_provider
    )
    monkeypatch.setenv("TAVILY_API_KEY", "")
    ctx = _start_run(
        app_conn_factory,
        scope_a,
        caps={**_WIDE_RUN_CAPS, "max_output_tokens": output_cap},
    )
    # Deep Agents adds system/tool prompts; this test limits output, not that input context.
    ctx = replace(
        ctx,
        control=replace(ctx.control, token_budget=replace(_PER_CALL, max_input_tokens=100_000)),
    )
    gateway = _assemble_tick_gateway(monkeypatch, app_conn_factory)
    model = GatewayBoundModelFactory(ctx, gateway)(_MODEL)
    container = build_container(
        store=PostgresTenantStore(app_conn_factory, scope=scope_a),
        run_guard=RunAuthorityMiddleware(assert_runnable=lambda: None),
    )
    subagents = build_agent_subagents(
        ctx=ctx, scope=scope_a, container=container, model=model, tracer=None
    )
    assert [spec["name"] for spec in subagents] == ["analyst"]
    graph = build_patrol_agent(container, model=model, subagents=subagents)

    def invoke() -> Any:
        return graph.invoke(
            {"messages": [{"role": "user", "content": "매장 정보 조사"}]},
            {"recursion_limit": 200},
            context=StoreOsContext(store_id=StoreId("store-001")),
        )

    if expected_calls < 3:
        with pytest.raises(ModelCallBlocked, match="remaining model budget exhausted"):
            invoke()
    else:
        assert invoke()["messages"][-1].content == "done"

    assert calls == ["parent", "analyst", "parent"][:expected_calls]
    rows = pg_admin.execute(
        "SELECT run_id, status, actual_output_tokens, actual_cost_krw "
        "FROM model_budget_reservations "
        "WHERE tenant_id=%s ORDER BY created_at, request_id",
        (DB_TENANT_A,),
    ).fetchall()
    assert len(rows) == expected_calls
    assert {str(row["run_id"]) for row in rows} == {ctx.identity.run_id}
    assert {row["status"] for row in rows} == {"settled"}
    assert sum(row["actual_output_tokens"] for row in rows) == expected_calls * 55
    assert sum(row["actual_cost_krw"] for row in rows) == expected_calls

    if expected_calls == 3:
        # A replacement worker must also see the child spend after the graph finishes.
        replacement = _assemble_tick_gateway(monkeypatch, app_conn_factory)
        assert _call(ctx, replacement).content == "done"
        with pytest.raises(ModelCallBlocked, match="remaining model budget exhausted"):
            _call(ctx, replacement)
        assert len(calls) == 4, "새 worker가 하위 에이전트의 사용량을 잊었다"
