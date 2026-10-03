import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier

import psycopg
import pytest
from src.domain.interfaces.ports import TokenBudget
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.observability.runtime_trace import ActiveRuntimeTracer
from src.infrastructure.okf.embedding import make_gateway_embedder

from test.builders import (
    make_identity,
    make_model_request,
    make_model_usage,
    make_policy,
    make_run_context,
)
from test.conftest import DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration

_CAPS = {
    "max_turns": 8,
    "step_budget": 40,
    "max_input_tokens": 100,
    "max_output_tokens": 100,
    "max_cost_krw": 100,
    "max_no_progress_turns": 3,
    "max_repeated_tool_calls": 4,
}
_BUDGET = TokenBudget(max_input_tokens=100, max_output_tokens=100, max_cost_krw=100)
_EMBEDDING_MODEL = "text-embedding-3-small"


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id, name) VALUES (%s, 'A'), (%s, 'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )


def _run(app_conn_factory, scope_a):
    run_id = str(uuid.uuid4())
    identity = make_identity(tenant_id=DB_TENANT_A, run_id=run_id)
    policy = make_policy(
        tenant_id=DB_TENANT_A,
        budget_caps=_CAPS,
        provider_allowlist=("anthropic", "openai"),
        embedding_provider="openai",
        embedding_model=_EMBEDDING_MODEL,
    )
    PostgresRunStateStore(app_conn_factory).create(identity, policy, scope_a)
    _lease(app_conn_factory, scope_a, identity)
    return identity, policy


def _lease(app_conn_factory, scope, identity):
    with app_conn_factory() as conn:
        scope.apply(conn)
        conn.execute(
            "UPDATE graph_runs SET lease_owner='model-test', "
            "lease_expires_at=now() + interval '5 minutes' WHERE tenant_id=%s AND run_id=%s",
            (identity.tenant_id, identity.run_id),
        )


def _reserve(ledger, request, policy, *, output=80):
    request = replace(request, lease_owner="model-test", run_version=0)
    return ledger.reserve(
        request,
        policy,
        _BUDGET,
        estimator_version="utf8-json-bytes-v1",
        estimated_input_tokens=10,
        reserved_output_tokens=output,
        reserved_cost_krw=20,
    )


def test_gateway_bound_model_carries_actual_claim_to_postgres_budget_admission(
    _seed, app_conn_factory, scope_a
):
    from src.infrastructure.agents.model_seam import GatewayBoundModelFactory, ModelCallBlocked

    identity, policy = _run(app_conn_factory, scope_a)
    base = make_run_context(lease_owner="model-test", run_version=0)
    ctx = replace(
        base, identity=identity, policy=policy, control=replace(base.control, token_budget=_BUDGET)
    )
    seen = []

    def provider(payload):
        seen.append(payload)
        return "candidate", make_model_usage(input_tokens=5, output_tokens=2)

    gateway = StaticModelGateway(
        provider=provider,
        provider_name="anthropic",
        model_name="claude",
        budget_ledger=PostgresModelBudgetLedger(app_conn_factory),
    )
    message = GatewayBoundModelFactory(ctx, gateway)("claude").invoke("hi")
    assert message.content == "candidate" and len(seen) == 1
    stale = replace(ctx, run_version=1)
    with pytest.raises(ModelCallBlocked, match="claim mismatch"):
        GatewayBoundModelFactory(stale, gateway)("claude").invoke("hi")
    assert len(seen) == 1


def test_postgres_ledger_settles_actual_usage_and_enforces_remaining(
    _seed, app_conn_factory, scope_a
):
    identity, policy = _run(app_conn_factory, scope_a)
    ledger = PostgresModelBudgetLedger(app_conn_factory)
    first = make_model_request(request_id="m1", identity=identity)
    assert _reserve(ledger, first, policy).allowed is True
    ledger.settle(
        first,
        make_model_usage(input_tokens=7, output_tokens=30),
    )
    with app_conn_factory() as conn:
        scope_a.apply(conn)
        evidence = conn.execute(
            "SELECT estimator_version, reserved_input_tokens, actual_input_tokens "
            "FROM model_budget_reservations "
            "WHERE tenant_id=%s AND run_id=%s AND request_id=%s",
            (identity.tenant_id, identity.run_id, first.request_id),
        ).fetchone()
    assert evidence == ("utf8-json-bytes-v1", 10, 7)
    assert evidence[2] - evidence[1] == -3

    second = replace(first, request_id="m2")
    assert _reserve(ledger, second, policy, output=70).allowed is True
    ledger.settle(
        second,
        make_model_usage(input_tokens=10, output_tokens=70),
    )
    denied = _reserve(ledger, replace(first, request_id="m3"), policy, output=1)
    assert denied.allowed is False
    assert denied.reason == "remaining model budget exhausted"


def test_active_cost_trace_requires_settled_measured_usage(
    _seed, app_conn_factory, scope_a, monkeypatch
):
    identity, policy = _run(app_conn_factory, scope_a)
    ledger = PostgresModelBudgetLedger(app_conn_factory)
    request = make_model_request(request_id="trace-cost", identity=identity)
    assert _reserve(ledger, request, policy).allowed is True
    tracer = ActiveRuntimeTracer(
        publisher=object(),
        trajectory_store=object(),  # type: ignore[arg-type]
        run_store=object(),
        conn_factory=app_conn_factory,
    )
    ctx = replace(
        make_run_context(tenant_id=identity.tenant_id, run_id=identity.run_id),
        identity=identity,
        policy=policy,
    )
    monkeypatch.setenv("APP_ENV", "prod")

    assert tracer.model_cost_ref(ctx, request.request_id) is None

    ledger.settle(
        request,
        make_model_usage(input_tokens=7, output_tokens=30),
    )
    assert tracer.model_cost_ref(ctx, request.request_id) == "model-budget:trace-cost"


def test_postgres_ledger_serializes_competing_reservations(_seed, app_conn_factory, scope_a):
    identity, policy = _run(app_conn_factory, scope_a)
    ledger = PostgresModelBudgetLedger(app_conn_factory)
    base = make_model_request(identity=identity)
    barrier = Barrier(2)

    def reserve(request_id: str) -> bool:
        barrier.wait()
        return _reserve(ledger, replace(base, request_id=request_id), policy).allowed

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(reserve, ("m1", "m2")))

    assert sorted(results) == [False, True]


def test_postgres_ledger_is_tenant_scoped(_seed, app_conn_factory, scope_a):
    identity, _policy = _run(app_conn_factory, scope_a)
    ledger = PostgresModelBudgetLedger(app_conn_factory)
    other_identity = replace(identity, tenant_id=DB_TENANT_B)
    request = make_model_request(request_id="m1", identity=other_identity)
    other_policy = make_policy(tenant_id=DB_TENANT_B, budget_caps=_CAPS)

    denied = _reserve(ledger, request, other_policy)

    assert denied.allowed is False
    assert denied.reason == "run budget ledger unavailable"


def test_postgres_settlement_is_idempotent_and_preserves_first_usage(
    _seed, app_conn_factory, scope_a
):
    identity, policy = _run(app_conn_factory, scope_a)
    ledger = PostgresModelBudgetLedger(app_conn_factory)
    request = make_model_request(request_id="m1", identity=identity)
    usage = make_model_usage(input_tokens=10, output_tokens=20)
    assert _reserve(ledger, request, policy, output=50).allowed is True

    ledger.settle(request, usage)
    ledger.settle(request, usage)
    with pytest.raises(ValueError, match="different usage"):
        ledger.settle(request, {**usage, "output_tokens": 21})

    assert _reserve(ledger, replace(request, request_id="m2"), policy, output=80).allowed is True


def test_postgres_estimated_settlement_persists_evidence_and_keeps_reservation_charged(
    _seed, app_conn_factory, scope_a
):
    identity, policy = _run(app_conn_factory, scope_a)
    ledger = PostgresModelBudgetLedger(app_conn_factory)
    request = make_model_request(request_id="estimated", identity=identity)
    assert _reserve(ledger, request, policy, output=80).allowed is True
    usage = make_model_usage(
        input_tokens=7,
        output_tokens=30,
        usage_provenance="estimated",
        usage_estimator_version="input:utf8-json-bytes-v1",
    )

    ledger.settle(request, usage)
    ledger.settle(request, usage)

    with app_conn_factory() as conn:
        scope_a.apply(conn)
        row = conn.execute(
            "SELECT actual_input_tokens, actual_output_tokens, actual_cost_krw, "
            "reported_input_tokens, reported_output_tokens, reported_cost_krw, "
            "usage_provenance, usage_estimator_version "
            "FROM model_budget_reservations "
            "WHERE tenant_id=%s AND run_id=%s AND request_id=%s",
            (identity.tenant_id, identity.run_id, request.request_id),
        ).fetchone()
    assert row == (
        10,
        80,
        20,
        7,
        30,
        1,
        "estimated",
        "input:utf8-json-bytes-v1",
    )
    denied = _reserve(ledger, replace(request, request_id="after-estimate"), policy, output=21)
    assert denied.allowed is False
    assert denied.reason == "remaining model budget exhausted"


def test_postgres_settlement_records_provider_cost_after_claim_expires(
    _seed, app_conn_factory, scope_a, pg_admin
):
    identity, policy = _run(app_conn_factory, scope_a)
    ledger = PostgresModelBudgetLedger(app_conn_factory)
    request = make_model_request(request_id="m1", identity=identity)
    assert _reserve(ledger, request, policy, output=50).allowed is True
    pg_admin.execute(
        "UPDATE graph_runs SET lease_expires_at=now() - interval '1 second' "
        "WHERE tenant_id=%s AND run_id=%s",
        (identity.tenant_id, identity.run_id),
    )

    ledger.settle(
        request,
        make_model_usage(input_tokens=10, output_tokens=20),
    )

    row = pg_admin.execute(
        "SELECT status, actual_output_tokens FROM model_budget_reservations "
        "WHERE tenant_id=%s AND run_id=%s AND request_id=%s",
        (identity.tenant_id, identity.run_id, request.request_id),
    ).fetchone()
    assert row["status"] == "settled"
    assert row["actual_output_tokens"] == 20


def test_postgres_unsettled_and_overage_usage_remain_charged(_seed, app_conn_factory, scope_a):
    identity, policy = _run(app_conn_factory, scope_a)
    ledger = PostgresModelBudgetLedger(app_conn_factory)
    pending = make_model_request(request_id="pending", identity=identity)
    assert _reserve(ledger, pending, policy).allowed is True
    assert _reserve(ledger, pending, policy).allowed is False
    blocked = _reserve(ledger, replace(pending, request_id="blocked"), policy, output=30)
    assert blocked.allowed is False

    overage_identity, overage_policy = _run(app_conn_factory, scope_a)
    overage = make_model_request(request_id="overage", identity=overage_identity)
    assert _reserve(ledger, overage, overage_policy).allowed is True
    ledger.settle(
        overage,
        make_model_usage(input_tokens=10, output_tokens=120),
    )
    assert (
        _reserve(
            ledger, replace(overage, request_id="after-overage"), overage_policy, output=1
        ).allowed
        is False
    )


def test_postgres_rejects_budget_larger_than_frozen_policy(_seed, app_conn_factory, scope_a):
    identity, policy = _run(app_conn_factory, scope_a)
    request = replace(
        make_model_request(request_id="m1", identity=identity),
        lease_owner="model-test",
        run_version=0,
    )
    denied = PostgresModelBudgetLedger(app_conn_factory).reserve(
        request,
        policy,
        TokenBudget(max_input_tokens=101, max_output_tokens=100, max_cost_krw=100),
        estimator_version="utf8-json-bytes-v1",
        estimated_input_tokens=10,
        reserved_output_tokens=10,
        reserved_cost_krw=10,
    )

    assert denied.allowed is False
    assert denied.reason == "model budget policy mismatch"


def test_postgres_ledger_rows_cannot_be_deleted_or_rewritten_by_app(
    _seed, app_conn_factory, scope_a
):
    identity, policy = _run(app_conn_factory, scope_a)
    ledger = PostgresModelBudgetLedger(app_conn_factory)
    request = make_model_request(request_id="m1", identity=identity)
    assert _reserve(ledger, request, policy).allowed is True

    with app_conn_factory() as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            scope_a.apply(conn)
            conn.execute(
                "DELETE FROM model_budget_reservations WHERE tenant_id=%s AND run_id=%s",
                (identity.tenant_id, identity.run_id),
            )

    ledger.settle(request, make_model_usage(input_tokens=10, output_tokens=20))
    with app_conn_factory() as conn:
        with pytest.raises(psycopg.errors.RaiseException), conn.transaction():
            scope_a.apply(conn)
            conn.execute(
                "UPDATE model_budget_reservations SET status='settled', actual_output_tokens=21 "
                "WHERE tenant_id=%s AND run_id=%s AND request_id=%s",
                (identity.tenant_id, identity.run_id, request.request_id),
            )


def test_okf_embedding_settles_against_its_persisted_run(_seed, app_conn_factory, scope_a):
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        run_id=str(uuid.uuid4()),
        model_name="deepseek-chat",
    )
    policy = make_policy(
        tenant_id=DB_TENANT_A,
        budget_caps=_CAPS,
        allowed_models=("deepseek-chat",),
        provider_allowlist=("deepseek", "openai"),
        embedding_provider="openai",
        embedding_model=_EMBEDDING_MODEL,
    )
    PostgresRunStateStore(app_conn_factory).create(identity, policy, scope_a)
    _lease(app_conn_factory, scope_a, identity)
    calls = []
    usage = make_model_usage(
        model_name=_EMBEDDING_MODEL,
        input_tokens=7,
        output_tokens=0,
        estimated_cost_krw=1,
    )
    gateway = StaticModelGateway(
        provider=lambda _payload: "unused",
        embedding_provider=lambda payload: (calls.append(payload) or [0.5], usage),
        embedding_provider_name=policy.embedding_provider,
        embedding_model_name=_EMBEDDING_MODEL,
        budget_ledger=PostgresModelBudgetLedger(app_conn_factory),
    )
    embed = make_gateway_embedder(
        gateway=gateway,
        policy=policy,
        budget=TokenBudget(max_input_tokens=100, max_output_tokens=0, max_cost_krw=100),
        identity=identity,
        logical_call_id="okf:settle:1",
        lease_owner="model-test",
        run_version=0,
    )

    vector, measured = embed("tenant query")

    assert vector == [0.5]
    assert measured == usage
    assert calls == [{"text": "[REDACTED]"}]
    with app_conn_factory() as conn:
        scope_a.apply(conn)
        row = conn.execute(
            "SELECT tenant_id::text, run_id::text, model_name, status, "
            "actual_input_tokens, actual_output_tokens FROM model_budget_reservations "
            "WHERE tenant_id=%s AND run_id=%s",
            (identity.tenant_id, identity.run_id),
        ).fetchone()
    assert row == (
        identity.tenant_id,
        identity.run_id,
        _EMBEDDING_MODEL,
        "settled",
        7,
        0,
    )


def test_okf_embedding_without_persisted_run_calls_provider_zero_times(_seed, app_conn_factory):
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        run_id=str(uuid.uuid4()),
        model_name="deepseek-chat",
    )
    policy = make_policy(
        tenant_id=DB_TENANT_A,
        budget_caps=_CAPS,
        allowed_models=("deepseek-chat",),
        provider_allowlist=("deepseek", "openai"),
        embedding_provider="openai",
        embedding_model=_EMBEDDING_MODEL,
    )
    calls = []
    gateway = StaticModelGateway(
        provider=lambda _payload: "unused",
        embedding_provider=lambda payload: (calls.append(payload) or [0.5], make_model_usage()),
        embedding_provider_name=policy.embedding_provider,
        embedding_model_name=_EMBEDDING_MODEL,
        budget_ledger=PostgresModelBudgetLedger(app_conn_factory),
    )
    embed = make_gateway_embedder(
        gateway=gateway,
        policy=policy,
        budget=TokenBudget(max_input_tokens=100, max_output_tokens=0, max_cost_krw=100),
        identity=identity,
        logical_call_id="okf:missing-run:1",
        lease_owner="model-test",
        run_version=0,
    )

    with pytest.raises(RuntimeError, match="run budget ledger unavailable"):
        embed("tenant query")
    assert calls == []


def test_okf_embedding_rejects_forged_stored_identity_or_policy_before_provider(
    _seed, app_conn_factory, scope_a
):
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        run_id=str(uuid.uuid4()),
        model_name="deepseek-chat",
    )
    policy = make_policy(
        tenant_id=DB_TENANT_A,
        budget_caps=_CAPS,
        allowed_models=("deepseek-chat",),
        provider_allowlist=("deepseek", "openai"),
        embedding_provider="openai",
        embedding_model=_EMBEDDING_MODEL,
    )
    PostgresRunStateStore(app_conn_factory).create(identity, policy, scope_a)
    _lease(app_conn_factory, scope_a, identity)
    calls = []
    gateway = StaticModelGateway(
        provider=lambda _payload: "unused",
        embedding_provider=lambda payload: (calls.append(payload) or [0.5], make_model_usage()),
        embedding_provider_name="openai",
        embedding_model_name=_EMBEDDING_MODEL,
        budget_ledger=PostgresModelBudgetLedger(app_conn_factory),
    )
    budget = TokenBudget(max_input_tokens=100, max_output_tokens=0, max_cost_krw=100)
    forged = (
        (replace(identity, actor_id="forged"), policy),
        (identity, replace(policy, approval_thresholds={"forged": "R0"})),
    )

    for index, (candidate_identity, candidate_policy) in enumerate(forged):
        embed = make_gateway_embedder(
            gateway=gateway,
            policy=candidate_policy,
            budget=budget,
            identity=candidate_identity,
            logical_call_id=f"okf:forged:{index}",
            lease_owner="model-test",
            run_version=0,
        )
        with pytest.raises(RuntimeError, match="model budget policy mismatch"):
            embed(f"tenant query {index}")

    assert calls == []


def test_terminal_run_blocks_okf_embedding_before_provider(
    _seed, app_conn_factory, scope_a, pg_admin
):
    identity, policy = _run(app_conn_factory, scope_a)
    pg_admin.execute(
        "UPDATE graph_runs SET status='completed' WHERE tenant_id=%s AND run_id=%s",
        (identity.tenant_id, identity.run_id),
    )
    calls = []
    gateway = StaticModelGateway(
        provider=lambda _payload: "unused",
        embedding_provider=lambda payload: (calls.append(payload) or [0.5], make_model_usage()),
        embedding_provider_name=policy.embedding_provider,
        embedding_model_name=policy.embedding_model,
        budget_ledger=PostgresModelBudgetLedger(app_conn_factory),
    )
    embed = make_gateway_embedder(
        gateway=gateway,
        policy=policy,
        budget=TokenBudget(max_input_tokens=100, max_output_tokens=0, max_cost_krw=100),
        identity=identity,
        logical_call_id="okf:terminal:1",
        lease_owner="model-test",
        run_version=0,
    )

    with pytest.raises(RuntimeError, match="run is not model-callable"):
        embed("tenant query")
    assert calls == []


def test_expired_run_lease_blocks_okf_embedding_before_provider(
    _seed, app_conn_factory, scope_a, pg_admin
):
    identity, policy = _run(app_conn_factory, scope_a)
    pg_admin.execute(
        "UPDATE graph_runs SET lease_expires_at=now() - interval '1 second' "
        "WHERE tenant_id=%s AND run_id=%s",
        (identity.tenant_id, identity.run_id),
    )
    calls = []
    gateway = StaticModelGateway(
        provider=lambda _payload: "unused",
        embedding_provider=lambda payload: (calls.append(payload) or [0.5], make_model_usage()),
        embedding_provider_name=policy.embedding_provider,
        embedding_model_name=policy.embedding_model,
        budget_ledger=PostgresModelBudgetLedger(app_conn_factory),
    )
    embed = make_gateway_embedder(
        gateway=gateway,
        policy=policy,
        budget=TokenBudget(max_input_tokens=100, max_output_tokens=0, max_cost_krw=100),
        identity=identity,
        logical_call_id="okf:expired:1",
        lease_owner="model-test",
        run_version=0,
    )

    with pytest.raises(RuntimeError, match="run claim mismatch"):
        embed("tenant query")
    assert calls == []


@pytest.mark.parametrize(
    ("lease_owner", "run_version"),
    (("stale-worker", 0), ("model-test", 99)),
)
def test_run_claim_mismatch_blocks_embedding_before_provider(
    _seed, app_conn_factory, scope_a, lease_owner, run_version
):
    identity, policy = _run(app_conn_factory, scope_a)
    calls = []
    gateway = StaticModelGateway(
        provider=lambda _payload: "unused",
        embedding_provider=lambda payload: (calls.append(payload) or [0.5], make_model_usage()),
        embedding_provider_name=policy.embedding_provider,
        embedding_model_name=policy.embedding_model,
        budget_ledger=PostgresModelBudgetLedger(app_conn_factory),
    )
    embed = make_gateway_embedder(
        gateway=gateway,
        policy=policy,
        budget=TokenBudget(max_input_tokens=100, max_output_tokens=0, max_cost_krw=100),
        identity=identity,
        logical_call_id=f"okf:claim:{lease_owner}:{run_version}",
        lease_owner=lease_owner,
        run_version=run_version,
    )

    with pytest.raises(RuntimeError, match="run claim mismatch"):
        embed("tenant query")
    assert calls == []


def test_settlement_rejects_forged_identity_and_preserves_reservation(
    _seed, app_conn_factory, scope_a
):
    identity, policy = _run(app_conn_factory, scope_a)
    ledger = PostgresModelBudgetLedger(app_conn_factory)
    request = make_model_request(request_id="m1", identity=identity)
    assert _reserve(ledger, request, policy).allowed is True

    with pytest.raises(ValueError, match="model budget identity mismatch"):
        ledger.settle(
            replace(request, identity=replace(identity, actor_id="forged")),
            make_model_usage(model_name=identity.model_name),
        )

    with app_conn_factory() as conn:
        scope_a.apply(conn)
        status = conn.execute(
            "SELECT status FROM model_budget_reservations "
            "WHERE tenant_id=%s AND run_id=%s AND request_id=%s",
            (identity.tenant_id, identity.run_id, request.request_id),
        ).fetchone()[0]
    assert status == "reserved"
