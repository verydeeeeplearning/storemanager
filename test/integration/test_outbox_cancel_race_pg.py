from __future__ import annotations

from threading import Event, Thread
from uuid import uuid4

import pytest
from src.domain.value_objects.manager import CancelOutcome
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.persistence.tenant_scope import GucTenantScope

pytestmark = pytest.mark.integration


def _enqueue(service: OutboxService, scope: GucTenantScope, suffix: str) -> str:
    outbox_id = service.enqueue(
        idempotency_key=f"cancel-race:{suffix}",
        job_type="notify",
        payload_ref=f"payload:{suffix}",
        scope=scope,
    )
    assert outbox_id is not None
    return outbox_id


def test_cancel_winning_claim_race_keeps_external_effect_at_zero(app_conn_factory, seed_tenants):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    service = OutboxService(app_conn_factory)
    outbox_id = _enqueue(service, scope, "cancel-wins")
    effects: list[str] = []

    assert service.request_cancel(outbox_id, scope) is CancelOutcome.CONFIRMED
    assert service.dispatch(scope, lambda payload: effects.append(payload) or "receipt") == 0
    assert effects == []
    assert service.status_of(outbox_id, scope) == "cancelled"


def test_claim_winning_cancel_race_records_request_and_allows_at_most_one_effect(
    app_conn_factory, seed_tenants, pg_admin
):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    service = OutboxService(app_conn_factory)
    outbox_id = _enqueue(service, scope, "claim-wins")
    effect_started = Event()
    release_effect = Event()
    effects: list[str] = []
    dispatched: list[int] = []

    def dispatcher(payload_ref: str) -> str:
        effects.append(payload_ref)
        effect_started.set()
        assert release_effect.wait(10)
        return "provider:receipt:one"

    worker = Thread(
        target=lambda: dispatched.append(
            service.dispatch(scope, dispatcher, worker_id="cancel-race-worker")
        )
    )
    worker.start()
    assert effect_started.wait(10)
    try:
        assert service.request_cancel(outbox_id, scope) is CancelOutcome.REQUESTED
        row = pg_admin.execute(
            "SELECT status,cancel_requested_at FROM outbox WHERE id=%s", (outbox_id,)
        ).fetchone()
        assert row["status"] == "leased"
        assert row["cancel_requested_at"] is not None
    finally:
        release_effect.set()
        worker.join(10)

    assert not worker.is_alive()
    assert dispatched == [1]
    assert effects == ["payload:claim-wins"]
    assert service.status_of(outbox_id, scope) == "dispatched"


def test_cancel_between_claim_and_provider_boundary_keeps_effect_at_zero(
    app_conn_factory, seed_tenants, pg_admin
):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    service = OutboxService(app_conn_factory)
    outbox_id = _enqueue(service, scope, "claimed-not-started")
    jobs = service._claim_dispatch_jobs(
        scope,
        include_failed=False,
        worker_id="claim-only-worker",
        lease_seconds=300,
    )
    assert [str(job["id"]) for job in jobs] == [outbox_id]

    assert service.request_cancel(outbox_id, scope) is CancelOutcome.CONFIRMED
    effects: list[str] = []
    assert (
        service._dispatch_claimed(
            jobs[0],
            lambda payload: effects.append(payload) or "provider:unexpected",
            scope,
        )
        == 0
    )

    assert effects == []
    assert pg_admin.execute(
        "SELECT status,dispatch_started_at FROM outbox WHERE id=%s", (outbox_id,)
    ).fetchone() == {"status": "cancelled", "dispatch_started_at": None}
    assert (
        pg_admin.execute(
            "SELECT status FROM driver_calls WHERE outbox_id=%s", (outbox_id,)
        ).fetchone()["status"]
        == "cancelled_before_dispatch"
    )


def test_cancel_requested_failed_row_is_never_reclaimed(app_conn_factory, seed_tenants, pg_admin):
    scope = GucTenantScope(seed_tenants["tenant_a"])
    service = OutboxService(app_conn_factory)
    outbox_id = _enqueue(service, scope, "failed-flagged")
    pg_admin.execute(
        "UPDATE outbox SET status='failed',cancel_requested_at=now() WHERE id=%s",
        (outbox_id,),
    )
    effects: list[str] = []

    assert (
        service.dispatch(
            scope,
            lambda payload: effects.append(payload) or "receipt",
            include_failed=True,
        )
        == 0
    )
    assert effects == []
    assert service.status_of(outbox_id, scope) == "failed"


def test_run_bound_outbox_waits_for_a_clean_terminal_completion(
    app_conn_factory, seed_tenants, pg_admin
):
    tenant_id = seed_tenants["tenant_a"]
    scope = GucTenantScope(tenant_id)
    run_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,run_version,status) VALUES (%s,%s,0,'running')",
        (run_id, tenant_id),
    )
    service = OutboxService(app_conn_factory)
    outbox_id = service.enqueue(
        idempotency_key=f"run-bound:{run_id}",
        job_type="capability_act",
        payload_ref="payload:run-bound",
        scope=scope,
        run_id=run_id,
    )
    assert outbox_id is not None
    effects: list[str] = []

    assert service.dispatch(scope, lambda ref: effects.append(ref) or "receipt") == 0
    assert effects == []
    pg_admin.execute(
        "UPDATE graph_runs SET status='completed',termination_reason='completed',"
        "run_version=run_version+1 WHERE run_id=%s",
        (run_id,),
    )
    assert service.dispatch(scope, lambda ref: effects.append(ref) or "receipt") == 1
    assert effects == ["payload:run-bound"]
