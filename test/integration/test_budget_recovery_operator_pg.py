"""Operator recovery sees delayed/orphaned reservations and never releases UNKNOWN."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from src.infrastructure.model.budget_reconciliation import PostgresModelBudgetReconciliation
from src.infrastructure.model.spend_ledger import PostgresRunlessSpendLedger

from test.builders import make_model_usage
from test.conftest import _ADMIN_DSN
from test.integration.test_runless_spend_recovery_pg import (
    _BUDGET,
    _insert_policy,
    _policy,
    _runless_request,
)

pytestmark = pytest.mark.integration


def _reserve(seed_tenants, pg_admin, app_conn_factory):
    tenant = seed_tenants["tenant_a"]
    _insert_policy(pg_admin, tenant)
    _, request = _runless_request(tenant, seed_tenants["store_a"], "operator-recovery")
    assert (
        PostgresRunlessSpendLedger(app_conn_factory)
        .reserve(
            request,
            _policy(tenant),
            _BUDGET,
            estimator_version="synthetic-input-v1",
            estimated_input_tokens=10,
            reserved_output_tokens=100,
            reserved_cost_krw=200,
        )
        .allowed
    )
    return tenant, request


def test_later_unknown_marker_does_not_erase_stored_usage(seed_tenants, pg_admin, app_conn_factory):
    tenant, request = _reserve(seed_tenants, pg_admin, app_conn_factory)
    queue = PostgresModelBudgetReconciliation(app_conn_factory)
    usage = make_model_usage(model_name="claude", input_tokens=10, output_tokens=20)
    for evidence in (usage, None):
        assert queue.mark_unknown(
            tenant_id=tenant,
            source="runless",
            reservation_key=request.request_id,
            reason_code="settlement_failed",
            usage=evidence,
        )
    assert (
        queue.reconcile(
            tenant_id=tenant, source="runless", reservation_key=request.request_id
        ).status
        == "reconciled"
    )


def test_operator_lists_delayed_and_orphaned_work_without_raw_payload(
    seed_tenants, pg_admin, app_conn_factory, capsys
):
    from scripts.ops import reconcile_model_budget

    tenant, request = _reserve(seed_tenants, pg_admin, app_conn_factory)
    pg_admin.execute(
        "INSERT INTO tenant_monthly_model_budget_reservations "
        "(tenant_id,month_start,source,reservation_key,request_id,store_id,"
        "policy_snapshot_hash,budget_policy_version,model_name,reserved_input_tokens,"
        "reserved_output_tokens,reserved_cost_krw,status,purpose,created_at) "
        "SELECT tenant_id,'2026-08-01',source,'operator-orphan','operator-orphan',store_id,"
        "policy_snapshot_hash,budget_policy_version,model_name,reserved_input_tokens,"
        "reserved_output_tokens,reserved_cost_krw,status,purpose,'2026-08-31T14:59:00Z' "
        "FROM tenant_monthly_model_budget_reservations WHERE tenant_id=%s",
        (tenant,),
    )
    request = replace(request, request_id="operator-orphan")
    args = ["list", "--tenant-id", tenant]
    env = {"STOREOS_SERVICE_DSN": _ADMIN_DSN}
    assert reconcile_model_budget.main(args, environ=env) == 1
    report = json.loads(capsys.readouterr().out)
    assert len(report["items"]) == 1
    assert report["items"][0]["reason_code"] == "reservation_without_result"
    assert report["items"][0]["reserved_cost_krw"] == 200
    assert report["items"][0]["month_start"] == "2026-08-01"
    retry = [
        "retry",
        "--tenant-id",
        tenant,
        "--source",
        "runless",
        "--reservation-key",
        request.request_id,
    ]
    assert reconcile_model_budget.main(retry, environ=env) == 1
    capsys.readouterr()
    # It is still visible while the worker's next attempt is in the future.
    assert reconcile_model_budget.main(args, environ=env) == 1
    delayed = json.loads(capsys.readouterr().out)
    assert len(delayed["items"]) == 1
    assert delayed["items"][0]["attempt_count"] == 1
    assert "payload" not in delayed["items"][0]
    assert (
        pg_admin.execute(
            "SELECT status FROM tenant_monthly_model_budget_reservations WHERE tenant_id=%s",
            (tenant,),
        ).fetchone()["status"]
        == "reserved"
    )
    assert (
        reconcile_model_budget.main(["list", "--tenant-id", seed_tenants["tenant_b"]], environ=env)
        == 0
    )
    assert json.loads(capsys.readouterr().out)["items"] == []
