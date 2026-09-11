"""BUD-02: durable UNKNOWN markers and exactly-once budget reconciliation."""

from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

import pytest
from src.domain.interfaces.ports import PrivacyDecision, TokenBudget
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.model.budget_ledger import PostgresModelBudgetLedger
from src.infrastructure.model.budget_reconciliation import (
    PostgresModelBudgetReconciliation,
    run_reservation_key,
)
from src.infrastructure.model.gateway import StaticModelGateway
from src.infrastructure.model.spend_ledger import PostgresRunlessSpendLedger
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.builders import make_identity, make_model_request, make_model_usage, make_policy

pytestmark = pytest.mark.integration

_CAPS = {
    "max_turns": 8,
    "step_budget": 40,
    "max_input_tokens": 1_000,
    "max_output_tokens": 1_000,
    "max_cost_krw": 1_000,
    "max_no_progress_turns": 3,
    "max_repeated_tool_calls": 4,
}
_BUDGET = TokenBudget(max_input_tokens=1_000, max_output_tokens=1_000, max_cost_krw=1_000)


def _policy(tenant_id: str):
    return make_policy(tenant_id=tenant_id, budget_caps=_CAPS)


def _insert_policy(pg_admin, tenant_id: str) -> None:
    pg_admin.execute(
        "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,max_runs_per_day,"
        "allowed_models,allowed_tools) VALUES (%s,100000,0,%s,%s)",
        (tenant_id, '["claude"]', "[]"),
    )


def _runless_request(tenant_id: str, store_id: str, request_id: str):
    identity = make_identity(
        tenant_id=tenant_id,
        store_id=store_id,
        run_id=str(uuid4()),
        model_name="claude",
    )
    return identity, make_model_request(
        request_id=request_id,
        purpose="assistant_query",
        identity=identity,
        raw_payload={"prompt": "오늘 운영 요약"},
    )


def _run_request(app_conn_factory, tenant_id: str, store_id: str, request_id: str):
    identity = make_identity(
        tenant_id=tenant_id,
        store_id=store_id,
        run_id=str(uuid4()),
        model_name="claude",
    )
    policy = _policy(tenant_id)
    PostgresRunStateStore(app_conn_factory).create(identity, policy, GucTenantScope(tenant_id))
    with app_conn_factory() as conn:
        GucTenantScope(tenant_id).apply(conn)
        conn.execute(
            "UPDATE graph_runs SET lease_owner='bud02-worker',"
            "lease_expires_at=now()+interval '5 minutes' "
            "WHERE tenant_id=%s AND run_id=%s",
            (tenant_id, identity.run_id),
        )
    return identity, make_model_request(request_id=request_id, identity=identity), policy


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


class _FailingCursor:
    def __init__(self, cursor, state: dict[str, bool]) -> None:
        self._cursor = cursor
        self._state = state

    def execute(self, query, params=None):
        normalized = " ".join(str(query).lower().split())
        if self._state["fail_event_insert"] and "insert into model_spend_events" in normalized:
            self._state["fail_event_insert"] = False
            raise RuntimeError("injected settlement storage outage")
        return self._cursor.execute(query, params)

    def __enter__(self):
        self._cursor.__enter__()
        return self

    def __exit__(self, *args):
        return self._cursor.__exit__(*args)

    def __getattr__(self, name):
        return getattr(self._cursor, name)


class _FailingConnection:
    def __init__(self, connection, state: dict[str, bool]) -> None:
        self._connection = connection
        self._state = state

    def __enter__(self):
        self._connection.__enter__()
        return self

    def __exit__(self, *args):
        return self._connection.__exit__(*args)

    def cursor(self, *args, **kwargs):
        return _FailingCursor(self._connection.cursor(*args, **kwargs), self._state)

    def __getattr__(self, name):
        return getattr(self._connection, name)


def test_runless_unknown_reconciles_once_and_keeps_reservation_month(
    seed_tenants, pg_admin, app_conn_factory
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    _insert_policy(pg_admin, tenant_id)
    identity, request = _runless_request(tenant_id, store_id, "lost-chat")
    ledger = PostgresRunlessSpendLedger(app_conn_factory)
    reservation = ledger.reserve(
        request,
        _policy(tenant_id),
        _BUDGET,
        estimator_version="bud02-input-v1",
        estimated_input_tokens=10,
        reserved_output_tokens=100,
        reserved_cost_krw=200,
    )
    assert reservation.allowed, reservation.reason

    reconciliation = PostgresModelBudgetReconciliation(app_conn_factory)
    assert reconciliation.mark_unknown(
        tenant_id=tenant_id,
        source="runless",
        reservation_key=request.request_id,
        reason_code="provider_timeout",
    )
    pending = reconciliation.pending(tenant_id=tenant_id)
    assert len(pending) == 1
    original_month = pending[0]["month_start"]
    usage = make_model_usage(model_name="claude", input_tokens=10, output_tokens=20)

    result = reconciliation.reconcile(
        tenant_id=tenant_id,
        source="runless",
        reservation_key=request.request_id,
        usage=usage,
    )
    assert result.status == "reconciled", result
    assert result.month_start == original_month
    replay = reconciliation.reconcile(
        tenant_id=tenant_id,
        source="runless",
        reservation_key=request.request_id,
        usage=usage,
    )
    assert replay.status == "already_reconciled"
    assert pg_admin.execute(
        "SELECT status,month_start,actual_input_tokens,actual_output_tokens,actual_cost_krw "
        "FROM tenant_monthly_model_budget_reservations "
        "WHERE tenant_id=%s AND source='runless' AND reservation_key=%s",
        (tenant_id, request.request_id),
    ).fetchone() == {
        "status": "settled",
        "month_start": original_month,
        "actual_input_tokens": 10,
        "actual_output_tokens": 20,
        "actual_cost_krw": usage["estimated_cost_krw"],
    }
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM model_spend_events WHERE tenant_id=%s AND request_id=%s",
            (tenant_id, request.request_id),
        ).fetchone()["n"]
        == 1
    )
    assert identity.store_id == store_id


def test_run_unknown_reconciles_source_and_monthly_rows_without_lease(
    seed_tenants, pg_admin, app_conn_factory
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    _insert_policy(pg_admin, tenant_id)
    identity, request, policy = _run_request(app_conn_factory, tenant_id, store_id, "lost-run")
    request = replace(request, lease_owner="bud02-worker", run_version=0)
    ledger = PostgresModelBudgetLedger(app_conn_factory)
    assert ledger.reserve(
        request,
        policy,
        _BUDGET,
        estimator_version="bud02-input-v1",
        estimated_input_tokens=10,
        reserved_output_tokens=100,
        reserved_cost_krw=200,
    ).allowed
    ledger.mark_unknown(request, reason_code="process_crash")

    usage = make_model_usage(model_name="claude", input_tokens=10, output_tokens=20)
    result = PostgresModelBudgetReconciliation(app_conn_factory).reconcile(
        tenant_id=tenant_id,
        source="run",
        reservation_key=run_reservation_key(identity.run_id, request.request_id),
        usage=usage,
    )
    assert result.status == "reconciled"
    source = pg_admin.execute(
        "SELECT status,actual_output_tokens,reported_output_tokens "
        "FROM model_budget_reservations WHERE tenant_id=%s AND run_id=%s AND request_id=%s",
        (tenant_id, identity.run_id, request.request_id),
    ).fetchone()
    assert source["status"] == "settled"
    assert source["actual_output_tokens"] == 20
    assert source["reported_output_tokens"] == 20
    queue = pg_admin.execute(
        "SELECT status,attempt_count FROM model_budget_reconciliation_queue "
        "WHERE tenant_id=%s AND source='run' AND reservation_key=%s",
        (tenant_id, run_reservation_key(identity.run_id, request.request_id)),
    ).fetchone()
    assert queue == {"status": "reconciled", "attempt_count": 1}


def test_provider_failure_marks_unknown_before_returning_block(
    seed_tenants, pg_admin, app_conn_factory
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    _insert_policy(pg_admin, tenant_id)
    identity, request = _runless_request(tenant_id, store_id, "provider-timeout")
    request = replace(request, privacy_decision=_privacy(request.request_id))
    calls = 0

    def provider(_payload):
        nonlocal calls
        calls += 1
        raise ValueError("timeout from provider")

    gateway = StaticModelGateway(
        provider=provider,
        provider_name="anthropic",
        model_name="claude",
        budget_ledger=PostgresRunlessSpendLedger(app_conn_factory),
    )
    result = gateway.complete(request, _policy(tenant_id), _BUDGET)
    assert result.decision.value == "BLOCK"
    assert result.reason == "provider call raised ValueError"
    assert calls == 1
    marker = pg_admin.execute(
        "SELECT status,reason_code,payload->>'error_code' AS error_code "
        "FROM model_budget_reconciliation_queue WHERE tenant_id=%s AND reservation_key=%s",
        (tenant_id, request.request_id),
    ).fetchone()
    assert marker == {
        "status": "unknown",
        "reason_code": "provider call raised ValueError",
        "error_code": "provider call raised ValueError",
    }


def test_settlement_storage_failure_is_queued_and_reconciled_once(
    seed_tenants, pg_admin, app_conn_factory
) -> None:
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    _insert_policy(pg_admin, tenant_id)
    identity, request = _runless_request(tenant_id, store_id, "settlement-outage")
    state = {"fail_event_insert": True}

    def failing_factory():
        return _FailingConnection(app_conn_factory(), state)

    ledger = PostgresRunlessSpendLedger(failing_factory)
    policy = _policy(tenant_id)
    assert ledger.reserve(
        request,
        policy,
        _BUDGET,
        estimator_version="bud02-input-v1",
        estimated_input_tokens=10,
        reserved_output_tokens=100,
        reserved_cost_krw=200,
    ).allowed
    usage = make_model_usage(model_name="claude", input_tokens=10, output_tokens=20)
    ledger.settle(request, usage)

    queue = pg_admin.execute(
        "SELECT status,reason_code,payload->>'error_code' AS error_code "
        "FROM model_budget_reconciliation_queue WHERE tenant_id=%s AND reservation_key=%s",
        (tenant_id, request.request_id),
    ).fetchone()
    assert queue == {
        "status": "unknown",
        "reason_code": "settlement_failed",
        "error_code": "settlement_failed",
    }
    reconciled = PostgresModelBudgetReconciliation(app_conn_factory).reconcile(
        tenant_id=tenant_id,
        source="runless",
        reservation_key=request.request_id,
        usage=usage,
    )
    assert reconciled.status == "reconciled"
    assert (
        pg_admin.execute(
            "SELECT count(*) AS n FROM model_spend_events WHERE tenant_id=%s AND request_id=%s",
            (tenant_id, request.request_id),
        ).fetchone()["n"]
        == 1
    )
