"""run_tick — claim→drive→checkpoint→outbox 한 패스 (PLAN_34 §3.2 · IMPL_TRAJECTORY A2).

실 PG(graph_runs·graph_checkpoints·outbox)로 자율 루프 한 패스를 검증한다: 구동·경계 checkpoint·
완료/부분진행 재개·outbox 멱등 1패스. DB 미가용 시 graceful skip.
"""

import uuid

import pytest
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.runtime.tick import DriveOutcome, run_tick

from test.conftest import DB_TENANT_A

pytestmark = pytest.mark.integration


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))


def _seed_run(pg_admin, *, status="created"):
    run_id = str(uuid.uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id, tenant_id, run_version, status) VALUES (%s, %s, 0, %s)",
        (run_id, DB_TENANT_A, status),
    )
    return run_id


def _expire_lease(pg_admin, run_id: str) -> None:
    pg_admin.execute(
        "UPDATE graph_runs SET lease_expires_at = now() - interval '1 min' WHERE run_id = %s",
        (run_id,),
    )


def _rt(app_conn_factory):
    return (
        PostgresRunQueue(app_conn_factory),
        PostgresRunStateStore(app_conn_factory),
        OutboxService(app_conn_factory),
    )


def test_tick_drives_checkpoints_completes(_seed, pg_admin, app_conn_factory, scope_a):
    run_id = _seed_run(pg_admin)
    queue, run_store, outbox = _rt(app_conn_factory)

    report = run_tick(
        queue=queue,
        run_store=run_store,
        outbox=outbox,
        driver=lambda c, s: DriveOutcome(done=True, event_name="context_loaded"),
        dispatcher=lambda ref: f"resp:{ref}",
        scope=scope_a,
        worker_id="tick-a",
    )
    assert report.advanced == (run_id,)
    assert report.completed == (run_id,)
    assert "context_loaded" in run_store.checkpoints(run_id, scope_a)
    # 완료 → 만료시켜도 재claim 0
    _expire_lease(pg_admin, run_id)
    assert queue.claim_due("tick-b", scope_a) == ()


def test_tick_skips_checkpoint_and_report_when_lease_reclaimed_during_driver(
    _seed, pg_admin, app_conn_factory, scope_a
):
    run_id = _seed_run(pg_admin)
    queue, run_store, outbox = _rt(app_conn_factory)

    def stale_driver(_claimed, _scope):
        _expire_lease(pg_admin, run_id)
        [reclaimed] = queue.claim_due("tick-b", scope_a)
        assert reclaimed.run_id == run_id
        return DriveOutcome(done=True, event_name="stale_done")

    report = run_tick(
        queue=queue,
        run_store=run_store,
        outbox=outbox,
        driver=stale_driver,
        dispatcher=lambda ref: ref,
        scope=scope_a,
        worker_id="tick-a",
    )

    assert report.advanced == ()
    assert report.completed == ()
    assert run_store.checkpoints(run_id, scope_a) == []
    row = pg_admin.execute(
        "SELECT status, lease_owner FROM graph_runs WHERE run_id = %s",
        (run_id,),
    ).fetchone()
    assert row["status"] == "created"
    assert row["lease_owner"] == "tick-b"


def test_tick_partial_resumes_next_tick(_seed, pg_admin, app_conn_factory, scope_a):
    run_id = _seed_run(pg_admin)
    queue, run_store, outbox = _rt(app_conn_factory)

    # 1차 tick: 미완료 → release
    r1 = run_tick(
        queue=queue,
        run_store=run_store,
        outbox=outbox,
        driver=lambda c, s: DriveOutcome(done=False, event_name="planned"),
        dispatcher=lambda ref: ref,
        scope=scope_a,
        worker_id="tick-a",
    )
    assert r1.advanced == (run_id,) and r1.completed == ()

    # 2차 tick: 재claim되어 완료
    r2 = run_tick(
        queue=queue,
        run_store=run_store,
        outbox=outbox,
        driver=lambda c, s: DriveOutcome(done=True, event_name="context_loaded"),
        dispatcher=lambda ref: ref,
        scope=scope_a,
        worker_id="tick-b",
    )
    assert r2.completed == (run_id,)
    assert run_store.checkpoints(run_id, scope_a) == ["planned", "context_loaded"]


def test_tick_outbox_idempotent_one_pass(_seed, app_conn_factory, scope_a):
    queue, run_store, outbox = _rt(app_conn_factory)
    outbox.enqueue(idempotency_key="job-1", job_type="notify", payload_ref="ref-1", scope=scope_a)

    r1 = run_tick(
        queue=queue,
        run_store=run_store,
        outbox=outbox,
        driver=lambda c, s: DriveOutcome(done=True, event_name="x"),
        dispatcher=lambda ref: f"resp:{ref}",
        scope=scope_a,
        worker_id="tick-a",
    )
    assert r1.dispatched == 1  # 첫 패스 dispatch

    r2 = run_tick(
        queue=queue,
        run_store=run_store,
        outbox=outbox,
        driver=lambda c, s: DriveOutcome(done=True, event_name="x"),
        dispatcher=lambda ref: f"resp:{ref}",
        scope=scope_a,
        worker_id="tick-a",
    )
    assert r2.dispatched == 0  # 이미 dispatched → 중복 0


def test_build_tick_runtime_runs_per_tenant(_seed, pg_admin, app_conn_factory, admin_conn_factory):
    """composition.build_tick_runtime — 테넌트별 GucTenantScope 순회 구동(seam driver 완료)."""
    from src.infrastructure.composition import build_tick_runtime

    run_id = _seed_run(pg_admin)
    runner = build_tick_runtime(
        app_factory=app_conn_factory, admin_factory=admin_conn_factory, worker_id="tick-local"
    )
    assert runner is not None
    report = runner()
    assert run_id in report["completed"]  # 기본 capability driver가 no-op run을 완료
    assert report["tenants"] >= 1
    # 관측 플래그(F-D-4): 실 capability 그래프 driver + 모델 구성 여부 노출.
    assert report["driver_kind"] == "capability"
    assert report["model_configured"] in (True, False)


def test_build_tick_runtime_none_without_db(monkeypatch):
    """app DSN 미설정이면 None(/tick 503)."""
    import src.infrastructure.composition as comp

    monkeypatch.setattr(comp, "state_db_dsn", lambda: None)
    assert comp.build_tick_runtime() is None
