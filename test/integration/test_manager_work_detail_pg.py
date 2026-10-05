"""U05 projections from real authority rows, without changing lifecycle contracts."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_case import NextUserAction
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.services.manager_next_check_display import NextCheckConsumerState
from src.domain.value_objects.approval import ApprovalContract
from src.domain.value_objects.manager import CaseLifecycle, NextActionKind
from src.infrastructure.api.main import create_app
from src.infrastructure.api.manager import PostgresManagerService
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.outbox.aggregate_saga import PostgresAggregateSagaService
from src.infrastructure.persistence.manager_case_stop_projection import read_case_stop_progress
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_aggregate_approval_saga_pg import _make_dispatchable, _stage_aggregate
from test.integration.test_manager_case_approval_outbox_pg import (
    _NOW,
    _mutation,
    _seed_active_run_case,
    _seed_linked_case,
)
from test.integration.test_manager_next_check_owner_pg import _resume, _seed
from test.integration.test_manager_reassessment_requests_pg import _reserve

pytestmark = pytest.mark.integration
AUTH = {"Authorization": "Bearer owner"}


def _detail(client, case):
    result = client.get(f"/v1/manager/cases/{case.case_id}", headers=AUTH)
    assert result.status_code == 200, result.text
    return result.json()


def test_stop_display_tracks_the_current_step_without_rewriting_lifecycle(
    pg_admin, app_conn_factory, seed_tenants
):
    client, case, run_id = _seed_active_run_case(
        pg_admin, app_conn_factory, seed_tenants, status="running", leased=True
    )
    assert _detail(client, case)["stop_progress"]["state"] == "none"
    result = client.post(
        f"/v1/manager/cases/{case.case_id}/stop", headers=AUTH, json=_mutation("u05-stop")
    )
    assert result.status_code == 200, result.text
    detail = _detail(client, case)
    assert detail["state"] == "needs_takeover"
    assert detail["execution_status"] == "failed_takeover"
    assert detail["stop_progress"]["state"] == "requested"
    assert PostgresRunQueue(app_conn_factory).consume_stop_request(
        run_id, GucTenantScope(seed_tenants["tenant_a"]), worker_id="active-worker", run_version=7
    )
    assert _detail(client, case)["stop_progress"]["state"] == "stopped"


@pytest.mark.parametrize(
    "status,delivery",
    [("dispatched", "already_sent"), ("outcome_unknown", "unknown"), ("pending", "cancelled")],
)
def test_stop_display_preserves_the_delivery_outcome(
    pg_admin, app_conn_factory, seed_tenants, make_approval, status, delivery
):
    client, case, linked = _seed_linked_case(
        pg_admin,
        app_conn_factory,
        seed_tenants,
        make_approval,
        lifecycle=CaseLifecycle.PLANNED,
    )
    pg_admin.execute("UPDATE outbox SET status=%s WHERE id=%s", (status, linked["outbox"]))
    result = client.post(
        f"/v1/manager/cases/{case.case_id}/stop", headers=AUTH, json=_mutation("u05-outbox")
    )
    assert result.status_code == 200, result.text
    assert _detail(client, case)["stop_progress"]["delivery"] == delivery


@pytest.mark.parametrize(
    "consumer,display",
    [("healthy", "scheduled"), ("delayed", "delayed"), ("disconnected", "disconnected")],
)
def test_next_check_shows_a_promise_only_with_a_live_consumer(
    pg_admin, app_conn_factory, seed_tenants, consumer, display
):
    client, case = _seed(pg_admin, app_conn_factory, seed_tenants)
    _resume(client, case)
    identity = ProductIdentity(
        seed_tenants["tenant_a"],
        "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        "owner",
        seed_tenants["store_a"],
    )
    service = PostgresManagerService(
        app_conn_factory,
        now=lambda: _NOW,
        next_check_consumer=lambda: NextCheckConsumerState(consumer),
    )
    client = TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda _: identity,
            manager_service=service,
        )
    )
    detail = _detail(client, case)
    assert detail["next_check_state"] == "scheduled"
    assert detail["next_check_display"] == display
    assert detail["due_at"] is not None
    assert detail["waiting_for"] is None
    assert detail["reassessment_pending"] is False
    briefing = client.get("/v1/manager/briefings/today", headers=AUTH).json()
    item = next(
        item
        for item in (*briefing["decision_items"], *briefing["in_progress_items"])
        if item["case_id"] == case.case_id
    )
    assert item["next_check_state"] == "scheduled"


def test_a_failed_consumer_probe_is_a_delay_not_a_healthy_promise(
    pg_admin, app_conn_factory, seed_tenants
):
    client, case = _seed(pg_admin, app_conn_factory, seed_tenants)
    _resume(client, case)

    def unavailable():
        raise RuntimeError("worker probe unavailable")

    service = PostgresManagerService(
        app_conn_factory, now=lambda: _NOW, next_check_consumer=unavailable
    )
    identity = ProductIdentity(
        seed_tenants["tenant_a"],
        "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        "owner",
        seed_tenants["store_a"],
    )
    assert service.case_detail(identity, case.case_id).next_check_display.value == "delayed"


def test_source_and_waiting_for_are_read_from_the_case_contract(
    pg_admin, app_conn_factory, seed_tenants
):
    client, case, _ = _seed_active_run_case(
        pg_admin, app_conn_factory, seed_tenants, status="running", leased=True
    )
    detail = _detail(client, case)
    assert detail["case"]["freshness"][
        "observed_at"
    ] == case.freshness.observed_at.isoformat().replace("+00:00", "Z")
    assert detail["due_at"] == case.due_at.isoformat().replace("+00:00", "Z")
    assert detail["case"]["freshness"]["is_stale"] is False
    identity = ProductIdentity(
        case.tenant_id, "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "owner", case.store_id
    )
    later = PostgresManagerService(app_conn_factory, now=lambda: _NOW + timedelta(minutes=1))
    assert later.case_detail(identity, case.case_id).case.freshness.is_stale is True


def test_expired_waiting_action_keeps_its_role_and_deadline_visible(
    pg_admin, app_conn_factory, seed_tenants, make_approval
):
    action = NextUserAction(
        kind=NextActionKind.APPROVE,
        label="발송 승인",
        choices=(),
        required_role="store_mgr",
        risk_tier=ActionRiskTier.R3,
        approval_contract=ApprovalContract.A1,
        preview_hash="b" * 64,
        expires_at=_NOW - timedelta(minutes=1),
        inaction_behavior="expires without execution",
    )
    client, case, _ = _seed_linked_case(
        pg_admin,
        app_conn_factory,
        seed_tenants,
        make_approval,
        lifecycle=CaseLifecycle.AWAITING_APPROVAL,
        next_user_action=action,
    )
    waiting = _detail(client, case)["waiting_for"]
    assert waiting["label"] == "발송 승인"
    assert waiting["required_role"] == "store_mgr"
    assert waiting["expires_at"] == action.expires_at.isoformat().replace("+00:00", "Z")
    assert waiting["is_expired"] is True


def test_pending_reassessment_is_visible_without_moving_the_next_check(
    pg_admin, app_conn_factory, seed_tenants
):
    client, case = _seed(pg_admin, app_conn_factory, seed_tenants)
    _resume(client, case)
    before = _detail(client, case)
    _reserve(
        app_conn_factory,
        {
            "tenant": case.tenant_id,
            "case": case,
            "commitment": {"commitment_id": before["next_check_commitment_id"]},
        },
        "b" * 64,
    )
    detail = _detail(client, case)
    assert detail["reassessment_pending"] is True
    assert detail["execution_next_check_at"] == before["execution_next_check_at"]


@pytest.mark.parametrize("restart", ["resume-monitoring", "assign", "acknowledge"])
def test_restarted_work_does_not_keep_the_old_stop_display(
    pg_admin, app_conn_factory, seed_tenants, restart
):
    client, case, run_id = _seed_active_run_case(
        pg_admin, app_conn_factory, seed_tenants, status="running", leased=True
    )
    stopped = client.post(
        f"/v1/manager/cases/{case.case_id}/stop", headers=AUTH, json=_mutation("u05-resume-stop")
    )
    assert stopped.status_code == 200, stopped.text
    assert PostgresRunQueue(app_conn_factory).consume_stop_request(
        run_id, GucTenantScope(seed_tenants["tenant_a"]), worker_id="active-worker", run_version=7
    )
    if restart == "resume-monitoring":
        _resume(client, case, version=stopped.json()["version"], key="u05-resume")
    else:
        body = {**_mutation(f"u05-{restart}"), "expected_case_version": stopped.json()["version"]}
        if restart == "assign":
            body["assignee_ref"] = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        restarted = client.post(
            f"/v1/manager/cases/{case.case_id}/{restart}", headers=AUTH, json=body
        )
        assert restarted.status_code == 200, restarted.text
    assert _detail(client, case)["stop_progress"]["state"] == "none"
    # K06 can later require a person again; the prior stop is no longer its cause.
    pg_admin.execute(
        "UPDATE manager_cases SET lifecycle='needs_takeover',next_check_at=NULL,"
        "version=version+1 WHERE case_id=%s",
        (case.case_id,),
    )
    detail = _detail(client, case)
    assert detail["stop_progress"]["state"] == "none"
    assert detail["execution_status"] == "failed_takeover"


@pytest.mark.parametrize("other_tenant", [False, True])
def test_stop_display_does_not_read_another_stores_outbox_authority(
    pg_admin, app_conn_factory, seed_tenants, make_approval, other_tenant
):
    _, case, _ = _seed_linked_case(pg_admin, app_conn_factory, seed_tenants, make_approval)
    tenant = seed_tenants["tenant_b" if other_tenant else "tenant_a"]
    store = seed_tenants["store_b"] if other_tenant else str(uuid4())
    if not other_tenant:
        pg_admin.execute(
            "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'other')", (store, tenant)
        )
    run, outbox = str(uuid4()), str(uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,status) VALUES (%s,%s,%s,'completed')",
        (run, tenant, store),
    )
    pg_admin.execute(
        "INSERT INTO outbox(id,tenant_id,run_id,idempotency_key,job_type,payload_ref,status) "
        "VALUES (%s,%s,%s,%s,'notify','payload:other','dispatched')",
        (outbox, tenant, run, outbox),
    )
    progress = read_case_stop_progress(
        app_conn_factory,
        replace(case, lifecycle=CaseLifecycle.NEEDS_TAKEOVER, outbox_refs=(f"outbox:{outbox}",)),
        GucTenantScope(case.tenant_id),
        requested=True,
    )
    assert progress.state.value == "unknown"
    assert progress.delivery == "unknown"


def test_partial_aggregate_execution_is_not_hidden_by_a_cancelled_envelope(
    pg_admin, app_conn_factory, seed_tenants
):
    scope, approval, run = _stage_aggregate(
        pg_admin, app_conn_factory, seed_tenants, deadline=datetime.now(UTC) + timedelta(hours=1)
    )
    _make_dispatchable(pg_admin, app_conn_factory, scope, approval, run)
    saga = PostgresAggregateSagaService(app_conn_factory)
    first = saga.claim_next(scope, worker_id="u05-aggregate")
    assert first is not None
    assert saga.confirm_dispatch(first, scope, authorization_guard=lambda _: None)
    saga.finish_step(first, scope, outcome="completed", receipt_ref="receipt:u05-first")
    saga.request_cancel(approval, scope)
    outbox = pg_admin.execute(
        "SELECT id::text,status FROM outbox WHERE approval_request_id=%s", (approval,)
    ).fetchone()
    assert outbox["status"] == "cancelled"
    _, case = _seed(pg_admin, app_conn_factory, seed_tenants)
    progress = read_case_stop_progress(
        app_conn_factory,
        replace(case, run_refs=(f"run:{run}",), outbox_refs=(f"outbox:{outbox['id']}",)),
        scope,
        requested=True,
    )
    assert progress.state.value == "stopped"
    assert progress.delivery == "already_sent"
