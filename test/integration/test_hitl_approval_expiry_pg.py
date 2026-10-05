from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from src.domain.entities.core import Actor
from src.domain.value_objects.run_state import RunStatus
from src.infrastructure.kernel.approval_expiry import PostgresApprovalExpirySweeper
from src.infrastructure.kernel.approval_reader import (
    ApprovalStateConflict,
    PostgresApprovalProcessor,
    PostgresApprovalStager,
)
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.policy.static_policy_provider import StaticPolicyProvider

from test.builders import make_identity
from test.conftest import DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration


def _park(app_conn_factory, scope, *, tenant_id: str, timeout_ms: int) -> tuple[str, str]:
    run_id = str(uuid.uuid4())
    identity = make_identity(
        tenant_id=tenant_id,
        run_id=run_id,
        actor_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        actor_role="platform_service_account",
        auth_type="platform_service_account",
        caller_actor_id=None,
        model_name="deepseek-chat",
        policy_version="static-v1",
        tool_registry_version="static-v1",
        model_policy_version="static-v1",
    )
    policy = StaticPolicyProvider(hitl_approval_timeout_ms=timeout_ms).snapshot_for(identity)
    PostgresRunStateStore(app_conn_factory).create(
        identity,
        policy,
        scope,
        status=RunStatus.WAITING_APPROVAL,
        capability="mon03",
    )
    approval_id = PostgresApprovalStager(app_conn_factory)(
        run_id,
        scope,
        {
            "tool_name": "draft_grant_match",
            "category": "propose",
            "tier": "R2",
            "requester_actor_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            "auth_type": "platform_service_account",
            "caller_actor_id": "",
            "tool_call_id": str(uuid.uuid4()),
            "preview_ref": f"preview:{run_id}",
        },
    )
    return run_id, approval_id


def _after_deadline() -> datetime:
    return datetime.now(UTC) + timedelta(days=2)


def _park_legacy(app_conn_factory, pg_admin, scope, *, tenant_id: str) -> tuple[str, str]:
    run_id = str(uuid.uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,run_version,status,capability) "
        "VALUES (%s,%s,0,'waiting_approval','mon03')",
        (run_id, tenant_id),
    )
    approval_id = PostgresApprovalStager(app_conn_factory)(
        run_id,
        scope,
        {
            "tool_name": "draft_grant_match",
            "category": "propose",
            "tier": "R2",
            "requester_actor_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            "auth_type": "platform_service_account",
            "caller_actor_id": "",
            "tool_call_id": str(uuid.uuid4()),
            "preview_ref": f"preview:{run_id}",
        },
    )
    return run_id, approval_id


def test_expired_pending_approval_and_waiting_run_terminalize_atomically(
    seed_tenants, app_conn_factory, pg_admin, scope_a
):
    run_id, approval_id = _park(app_conn_factory, scope_a, tenant_id=DB_TENANT_A, timeout_ms=60_000)
    report = PostgresApprovalExpirySweeper(app_conn_factory).sweep(
        DB_TENANT_A, now=_after_deadline()
    )

    approval = pg_admin.execute(
        "SELECT status,decided_at,decided_by FROM approval_requests WHERE id=%s",
        (approval_id,),
    ).fetchone()
    run = pg_admin.execute(
        "SELECT status,termination_reason,run_version FROM graph_runs WHERE run_id=%s",
        (run_id,),
    ).fetchone()
    events = pg_admin.execute(
        "SELECT event_name,payload_ref FROM graph_checkpoints WHERE run_id=%s",
        (run_id,),
    ).fetchall()
    assert report.timed_out_runs == 1
    assert approval["status"] == "expired"
    assert approval["decided_at"] is not None and approval["decided_by"] is None
    assert (run["status"], run["termination_reason"], run["run_version"]) == (
        "timed_out",
        "timed_out",
        1,
    )
    assert events == [{"event_name": "approval.timed_out", "payload_ref": None}]


def test_expiry_is_tenant_rls_scoped_and_batch_bounded(
    seed_tenants, app_conn_factory, pg_admin, scope_a
):
    scope_b = GucTenantScope(DB_TENANT_B)
    first, _ = _park(app_conn_factory, scope_a, tenant_id=DB_TENANT_A, timeout_ms=60_000)
    second, _ = _park(app_conn_factory, scope_a, tenant_id=DB_TENANT_A, timeout_ms=60_000)
    other, _ = _park(app_conn_factory, scope_b, tenant_id=DB_TENANT_B, timeout_ms=60_000)
    report = PostgresApprovalExpirySweeper(app_conn_factory, batch_size=1).sweep(
        DB_TENANT_A, now=_after_deadline()
    )

    rows = pg_admin.execute(
        "SELECT run_id,status FROM graph_runs WHERE run_id=ANY(%s) ORDER BY run_id",
        ([first, second, other],),
    ).fetchall()
    a_statuses = [row["status"] for row in rows if str(row["run_id"]) in {first, second}]
    other_status = next(row["status"] for row in rows if str(row["run_id"]) == other)
    assert report.timed_out_runs == 1
    assert report.invalid_policy_runs == 0
    assert report.backlog_may_remain is True
    assert sorted(a_statuses) == ["timed_out", "waiting_approval"]
    assert other_status == "waiting_approval"


def test_legacy_waiting_approval_without_frozen_timeout_fails_closed(
    seed_tenants, app_conn_factory, pg_admin, scope_a
):
    run_id, approval_id = _park_legacy(app_conn_factory, pg_admin, scope_a, tenant_id=DB_TENANT_A)

    report = PostgresApprovalExpirySweeper(app_conn_factory).sweep(DB_TENANT_A)

    approval = pg_admin.execute(
        "SELECT status FROM approval_requests WHERE id=%s", (approval_id,)
    ).fetchone()["status"]
    run = pg_admin.execute(
        "SELECT status,termination_reason FROM graph_runs WHERE run_id=%s", (run_id,)
    ).fetchone()
    events = pg_admin.execute(
        "SELECT event_name,payload_ref FROM graph_checkpoints WHERE run_id=%s", (run_id,)
    ).fetchall()
    assert report.timed_out_runs == 0
    assert report.invalid_policy_runs == 1
    assert approval == "expired"
    assert (run["status"], run["termination_reason"]) == (
        "failed",
        "version_unavailable",
    )
    assert events == [{"event_name": "approval.version_unavailable", "payload_ref": None}]


def test_approval_decision_and_expiry_race_has_one_atomic_winner(
    seed_tenants, app_conn_factory, pg_admin, scope_a
):
    run_id, approval_id = _park(app_conn_factory, scope_a, tenant_id=DB_TENANT_A, timeout_ms=60_000)
    expiry_now = _after_deadline()
    # Establish both sessions before the lock-order timer. The migration-heavy
    # suite can delay a new TCP/DB handshake during a PostgreSQL checkpoint; that
    # is not part of the approval-vs-expiry transaction race being measured.
    approve_conn = app_conn_factory()
    expiry_conn = app_conn_factory()
    barrier = threading.Barrier(2)
    outcomes: list[str] = []
    unexpected: list[BaseException] = []

    def approve() -> None:
        barrier.wait()
        try:
            PostgresApprovalProcessor(lambda: approve_conn).approve(
                approval_id,
                scope_a,
                approver=Actor(id=str(uuid.uuid4()), role="tenant", tenant_id=DB_TENANT_A),
            )
            outcomes.append("approved")
        except ApprovalStateConflict:
            outcomes.append("approval_lost")
        except BaseException as exc:  # pragma: no cover - asserted in the parent thread
            unexpected.append(exc)

    def expire() -> None:
        barrier.wait()
        try:
            report = PostgresApprovalExpirySweeper(lambda: expiry_conn).sweep(
                DB_TENANT_A, now=expiry_now
            )
            outcomes.append("expired" if report.timed_out_runs else "expiry_lost")
        except BaseException as exc:  # pragma: no cover - asserted in the parent thread
            unexpected.append(exc)

    threads = [threading.Thread(target=approve), threading.Thread(target=expire)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    alive = [thread for thread in threads if thread.is_alive()]
    if alive:
        for thread, conn in zip(threads, (approve_conn, expiry_conn), strict=True):
            if thread.is_alive() and not conn.closed:
                conn.cancel()
                thread.join(timeout=2)
    assert alive == []
    assert unexpected == []

    approval = pg_admin.execute(
        "SELECT status FROM approval_requests WHERE id=%s", (approval_id,)
    ).fetchone()["status"]
    run = pg_admin.execute("SELECT status FROM graph_runs WHERE run_id=%s", (run_id,)).fetchone()[
        "status"
    ]
    outbox_count = pg_admin.execute(
        "SELECT count(*) AS n FROM outbox WHERE approval_request_id=%s", (approval_id,)
    ).fetchone()["n"]
    assert sorted(outcomes) in (["approval_lost", "expired"], ["approved", "expiry_lost"])
    assert (approval, run, outbox_count) in (
        ("expired", "timed_out", 0),
        ("approved", "resuming", 1),
    )
