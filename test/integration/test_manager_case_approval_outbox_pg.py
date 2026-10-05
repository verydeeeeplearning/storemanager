from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_case import CaseChange
from src.domain.value_objects.manager import CaseLifecycle, EffectCapability
from src.infrastructure.api.main import create_app
from src.infrastructure.api.manager import PostgresManagerService
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.persistence.manager_case_repository import (
    PostgresManagerCaseRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.manager_case_support import make_case_change

pytestmark = pytest.mark.integration

_NOW = datetime(2026, 7, 14, 3, 0, tzinfo=UTC)
_OWNER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


def _seed_linked_case(
    pg_admin,
    app_conn_factory,
    seed_tenants,
    make_approval,
    *,
    lifecycle=CaseLifecycle.DETECTED,
    next_user_action=None,
):
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'owner','active')",
        (str(uuid4()), tenant_id, _OWNER, store_id),
    )
    waiting_run = str(uuid4())
    completed_run = str(uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,run_version,status) "
        "VALUES (%s,%s,%s,0,'waiting_approval'),(%s,%s,%s,0,'completed')",
        (waiting_run, tenant_id, store_id, completed_run, tenant_id, store_id),
    )
    pending_approval = make_approval(tenant_id, idem=f"pending:{waiting_run}", run_id=waiting_run)
    approved_approval = make_approval(
        tenant_id, idem=f"approved:{completed_run}", run_id=completed_run
    )
    pg_admin.execute(
        "UPDATE approval_requests SET status='approved',decided_at=%s WHERE id=%s",
        (_NOW, approved_approval),
    )
    outbox_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO outbox(id,tenant_id,approval_request_id,idempotency_key,job_type,"
        "payload_ref,status) VALUES (%s,%s,%s,%s,'notify','payload:linked','pending')",
        (outbox_id, tenant_id, approved_approval, f"outbox:{outbox_id}"),
    )
    opened = make_case_change(
        tenant_id,
        store_id,
        source_fingerprint="4" * 64,
        effect_capability=EffectCapability.EXTERNAL_EFFECT,
    )
    linked = CaseChange(
        case=replace(
            opened.case,
            lifecycle=lifecycle,
            next_user_action=next_user_action,
            run_refs=(f"run:{waiting_run}", f"run:{completed_run}"),
            approval_refs=(
                f"approval:{pending_approval}",
                f"approval:{approved_approval}",
            ),
            outbox_refs=(f"outbox:{outbox_id}",),
        ),
        event=opened.event,
    )
    created = PostgresManagerCaseRepository(app_conn_factory).create(
        linked,
        GucTenantScope(tenant_id),
        store_id=store_id,
    )
    identity = ProductIdentity(tenant_id, _OWNER, "owner", store_id)
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda _token: identity,
        manager_service=PostgresManagerService(app_conn_factory, now=lambda: _NOW),
    )
    return (
        TestClient(app),
        created,
        {
            "waiting_run": waiting_run,
            "completed_run": completed_run,
            "pending_approval": pending_approval,
            "approved_approval": approved_approval,
            "outbox": outbox_id,
        },
    )


def _mutation(key: str) -> dict[str, object]:
    return {
        "expected_case_version": 1,
        "idempotency_key": key,
        "actor_intent": "stop linked automation and pending external effect",
        "client_observed_at": _NOW.isoformat(),
    }


def _seed_active_run_case(
    pg_admin,
    app_conn_factory,
    seed_tenants,
    *,
    status: str,
    leased: bool,
):
    tenant_id = seed_tenants["tenant_a"]
    store_id = seed_tenants["store_a"]
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,'owner','active')",
        (str(uuid4()), tenant_id, _OWNER, store_id),
    )
    run_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,run_version,status,lease_owner,"
        "lease_expires_at) VALUES (%s,%s,%s,7,%s,%s,%s)",
        (
            run_id,
            tenant_id,
            store_id,
            status,
            "active-worker" if leased else None,
            _NOW + timedelta(minutes=10) if leased else None,
        ),
    )
    opened = make_case_change(
        tenant_id,
        store_id,
        source_fingerprint=run_id.replace("-", "")[:32].ljust(64, "0"),
    )
    linked = CaseChange(
        case=replace(
            opened.case,
            lifecycle=CaseLifecycle.PLANNED if leased else opened.case.lifecycle,
            run_refs=(f"run:{run_id}",),
        ),
        event=opened.event,
    )
    case = PostgresManagerCaseRepository(app_conn_factory).create(
        linked,
        GucTenantScope(tenant_id),
        store_id=store_id,
    )
    identity = ProductIdentity(tenant_id, _OWNER, "owner", store_id)
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda _token: identity,
        manager_service=PostgresManagerService(app_conn_factory, now=lambda: _NOW),
    )
    return TestClient(app), case, run_id


def test_linked_stop_propagates_to_approval_run_and_outbox_before_case(
    pg_admin, app_conn_factory, seed_tenants, make_approval
):
    client, case, refs = _seed_linked_case(pg_admin, app_conn_factory, seed_tenants, make_approval)

    response = client.post(
        f"/v1/manager/cases/{case.case_id}/stop",
        headers={"Authorization": "Bearer owner"},
        json=_mutation("linked-stop-all-authorities"),
    )

    assert response.status_code == 200, response.text
    assert response.json()["lifecycle"] == "cancelled"
    approvals = pg_admin.execute(
        "SELECT id::text,status FROM approval_requests WHERE id=ANY(%s::uuid[]) ORDER BY id",
        ([refs["pending_approval"], refs["approved_approval"]],),
    ).fetchall()
    assert {row["id"]: row["status"] for row in approvals} == {
        refs["pending_approval"]: "cancelled",
        refs["approved_approval"]: "approved",
    }
    runs = pg_admin.execute(
        "SELECT run_id::text,status FROM graph_runs WHERE run_id=ANY(%s::uuid[])",
        ([refs["waiting_run"], refs["completed_run"]],),
    ).fetchall()
    assert {row["run_id"]: row["status"] for row in runs} == {
        refs["waiting_run"]: "cancelled",
        refs["completed_run"]: "completed",
    }
    assert (
        pg_admin.execute(
            "SELECT stop_requested_at FROM graph_runs WHERE run_id=%s",
            (refs["completed_run"],),
        ).fetchone()["stop_requested_at"]
        is None
    )
    assert (
        pg_admin.execute("SELECT status FROM outbox WHERE id=%s", (refs["outbox"],)).fetchone()[
            "status"
        ]
        == "cancelled"
    )


def test_case_event_failure_rolls_back_all_authority_changes(
    pg_admin, app_conn_factory, seed_tenants, make_approval
):
    client, case, refs = _seed_linked_case(pg_admin, app_conn_factory, seed_tenants, make_approval)
    collision_key = "linked-stop-rollback"
    collision = make_case_change(
        seed_tenants["tenant_a"],
        seed_tenants["store_a"],
        source_fingerprint="5" * 64,
        idempotency_key=collision_key,
    )
    PostgresManagerCaseRepository(app_conn_factory).create(
        CaseChange(case=replace(collision.case, run_refs=()), event=collision.event),
        GucTenantScope(seed_tenants["tenant_a"]),
        store_id=seed_tenants["store_a"],
    )

    response = client.post(
        f"/v1/manager/cases/{case.case_id}/stop",
        headers={"Authorization": "Bearer owner"},
        json=_mutation(collision_key),
    )

    assert response.status_code == 409
    assert pg_admin.execute(
        "SELECT lifecycle,version FROM manager_cases WHERE case_id=%s", (case.case_id,)
    ).fetchone() == {"lifecycle": "detected", "version": 1}
    assert (
        pg_admin.execute(
            "SELECT status FROM approval_requests WHERE id=%s", (refs["pending_approval"],)
        ).fetchone()["status"]
        == "pending"
    )
    assert (
        pg_admin.execute(
            "SELECT status FROM graph_runs WHERE run_id=%s", (refs["waiting_run"],)
        ).fetchone()["status"]
        == "waiting_approval"
    )
    assert pg_admin.execute(
        "SELECT status,cancel_requested_at FROM outbox WHERE id=%s", (refs["outbox"],)
    ).fetchone() == {"status": "pending", "cancel_requested_at": None}
    assert pg_admin.execute(
        "SELECT stop_requested_at,stop_consumed_at FROM graph_runs WHERE run_id=%s",
        (refs["waiting_run"],),
    ).fetchone() == {"stop_requested_at": None, "stop_consumed_at": None}


@pytest.mark.parametrize(
    "status",
    ("context_loading", "planning", "running", "resuming", "dispatching", "cancelling"),
)
def test_unleased_active_states_consume_durable_stop_at_the_safe_boundary(
    pg_admin, app_conn_factory, seed_tenants, status
):
    client, case, run_id = _seed_active_run_case(
        pg_admin,
        app_conn_factory,
        seed_tenants,
        status=status,
        leased=False,
    )

    response = client.post(
        f"/v1/manager/cases/{case.case_id}/stop",
        headers={"Authorization": "Bearer owner"},
        json=_mutation(f"stop:{status}"),
    )

    assert response.status_code == 200, response.text
    assert response.json()["lifecycle"] == "cancelled"
    row = pg_admin.execute(
        "SELECT status,termination_reason,stop_reason,stop_requested_by,"
        "stop_requested_run_version,stop_requested_at,stop_consumed_at "
        "FROM graph_runs WHERE run_id=%s",
        (run_id,),
    ).fetchone()
    assert row["status"] == "cancelled"
    assert row["termination_reason"] == "cancelled"
    assert row["stop_reason"] == "manager.stop_after_step"
    assert row["stop_requested_by"] == _OWNER
    assert row["stop_requested_run_version"] == 7
    assert row["stop_requested_at"] == _NOW
    assert row["stop_consumed_at"] == _NOW


def test_leased_run_finishes_current_step_then_only_its_fenced_worker_consumes_stop(
    pg_admin, app_conn_factory, seed_tenants
):
    client, case, run_id = _seed_active_run_case(
        pg_admin,
        app_conn_factory,
        seed_tenants,
        status="running",
        leased=True,
    )
    response = client.post(
        f"/v1/manager/cases/{case.case_id}/stop",
        headers={"Authorization": "Bearer owner"},
        json=_mutation("leased-stop"),
    )
    assert response.status_code == 200, response.text
    assert response.json()["lifecycle"] == "needs_takeover"
    assert pg_admin.execute(
        "SELECT status,run_version,stop_requested_run_version,stop_consumed_at "
        "FROM graph_runs WHERE run_id=%s",
        (run_id,),
    ).fetchone() == {
        "status": "running",
        "run_version": 8,
        "stop_requested_run_version": 7,
        "stop_consumed_at": None,
    }

    queue = PostgresRunQueue(app_conn_factory)
    assert not queue.consume_stop_request(
        run_id,
        GucTenantScope(seed_tenants["tenant_b"]),
        worker_id="active-worker",
        run_version=7,
    )
    assert queue.consume_stop_request(
        run_id,
        GucTenantScope(seed_tenants["tenant_a"]),
        worker_id="active-worker",
        run_version=7,
    )
    version = pg_admin.execute(
        "SELECT run_version FROM graph_runs WHERE run_id=%s", (run_id,)
    ).fetchone()["run_version"]
    assert not queue.consume_stop_request(
        run_id,
        GucTenantScope(seed_tenants["tenant_a"]),
        worker_id="active-worker",
        run_version=7,
    )
    final = pg_admin.execute(
        "SELECT status,termination_reason,stop_consumed_at,run_version "
        "FROM graph_runs WHERE run_id=%s",
        (run_id,),
    ).fetchone()
    assert final["status"] == "cancelled"
    assert final["termination_reason"] == "cancelled"
    assert final["stop_consumed_at"] is not None
    assert final["run_version"] == version


def test_crashed_worker_stop_is_consumed_after_lease_expiry_without_reclaim(
    pg_admin, app_conn_factory, seed_tenants
):
    client, case, run_id = _seed_active_run_case(
        pg_admin,
        app_conn_factory,
        seed_tenants,
        status="planning",
        leased=True,
    )
    response = client.post(
        f"/v1/manager/cases/{case.case_id}/takeover",
        headers={"Authorization": "Bearer owner"},
        json=_mutation("crashed-worker-takeover"),
    )
    assert response.status_code == 200, response.text
    pg_admin.execute(
        "UPDATE graph_runs SET lease_expires_at=now()-interval '1 second' WHERE run_id=%s",
        (run_id,),
    )

    queue = PostgresRunQueue(app_conn_factory)
    scope = GucTenantScope(seed_tenants["tenant_a"])
    assert queue.claim_due("replacement", scope, limit=1) == ()
    first = pg_admin.execute(
        "SELECT status,stop_reason,stop_consumed_at,run_version FROM graph_runs WHERE run_id=%s",
        (run_id,),
    ).fetchone()
    assert first["status"] == "cancelled"
    assert first["stop_reason"] == "manager.take_over"
    assert first["stop_consumed_at"] is not None
    assert queue.claim_due("replacement", scope, limit=1) == ()
    assert (
        pg_admin.execute(
            "SELECT run_version FROM graph_runs WHERE run_id=%s", (run_id,)
        ).fetchone()["run_version"]
        == first["run_version"]
    )


def test_resume_monitoring_after_authority_first_takeover_creates_no_run_or_outbox(
    pg_admin, app_conn_factory, seed_tenants
):
    client, case, run_id = _seed_active_run_case(
        pg_admin,
        app_conn_factory,
        seed_tenants,
        status="running",
        leased=True,
    )
    takeover = client.post(
        f"/v1/manager/cases/{case.case_id}/takeover",
        headers={"Authorization": "Bearer owner"},
        json=_mutation("resume-monitoring-takeover"),
    )
    assert takeover.status_code == 200, takeover.text
    assert takeover.json()["lifecycle"] == "needs_takeover"
    queue = PostgresRunQueue(app_conn_factory)
    scope = GucTenantScope(seed_tenants["tenant_a"])
    assert queue.consume_stop_request(
        run_id,
        scope,
        worker_id="active-worker",
        run_version=7,
    )
    before_run = pg_admin.execute(
        "SELECT status,run_version,stop_consumed_at FROM graph_runs WHERE run_id=%s",
        (run_id,),
    ).fetchone()
    before_counts = pg_admin.execute(
        "SELECT (SELECT count(*) FROM graph_runs WHERE tenant_id=%s) AS runs,"
        "(SELECT count(*) FROM outbox WHERE tenant_id=%s) AS outbox",
        (seed_tenants["tenant_a"], seed_tenants["tenant_a"]),
    ).fetchone()
    body = {
        "expected_case_version": 2,
        "idempotency_key": "resume-monitoring-after-takeover",
        "actor_intent": "observe the stopped work without starting another effect",
        "client_observed_at": _NOW.isoformat(),
        "monitoring_ref": "monitoring:case:after-takeover",
        "next_check_at": (_NOW + timedelta(minutes=30)).isoformat(),
        "evidence_refs": ["evidence:run-stop:confirmed"],
    }

    resumed = client.post(
        f"/v1/manager/cases/{case.case_id}/resume-monitoring",
        headers={"Authorization": "Bearer owner"},
        json=body,
    )
    replay = client.post(
        f"/v1/manager/cases/{case.case_id}/resume-monitoring",
        headers={"Authorization": "Bearer owner"},
        json=body,
    )

    assert resumed.status_code == replay.status_code == 200
    assert resumed.json()["lifecycle"] == "monitoring"
    assert resumed.json()["version"] == replay.json()["version"] == 3
    assert (
        pg_admin.execute(
            "SELECT status,run_version,stop_consumed_at FROM graph_runs WHERE run_id=%s",
            (run_id,),
        ).fetchone()
        == before_run
    )
    assert (
        pg_admin.execute(
            "SELECT (SELECT count(*) FROM graph_runs WHERE tenant_id=%s) AS runs,"
            "(SELECT count(*) FROM outbox WHERE tenant_id=%s) AS outbox",
            (seed_tenants["tenant_a"], seed_tenants["tenant_a"]),
        ).fetchone()
        == before_counts
    )
    current = PostgresManagerCaseRepository(app_conn_factory).load(
        case.case_id,
        scope,
        store_id=seed_tenants["store_a"],
    )
    assert current.run_refs == case.run_refs
    assert "monitoring:case:after-takeover" in current.evidence_refs
