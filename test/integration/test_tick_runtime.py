"""run_tick — claim→drive→checkpoint→outbox 한 패스 (PLAN_34 §3.2 · IMPL_TRAJECTORY A2).

실 PG(graph_runs·graph_checkpoints·outbox)로 자율 루프 한 패스를 검증한다: 구동·경계 checkpoint·
완료/부분진행 재개·outbox 멱등 1패스. DB 미가용 시 graceful skip.
"""

import logging
import uuid
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from src.domain.services.async_handoff import VersionUnavailable
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.runtime.tick import DriveOutcome, run_tick

from test.conftest import DB_TENANT_A, DB_TENANT_B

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
    # The stale worker writes no success checkpoint, while the reclaiming queue
    # durably records the expired lease and consumes one outer retry allowance.
    assert run_store.checkpoints(run_id, scope_a) == ["runtime.lease_expired.retry_scheduled"]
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


def test_tick_marks_version_unavailable_as_failed(_seed, pg_admin, app_conn_factory, scope_a):
    run_id = _seed_run(pg_admin)
    queue, run_store, outbox = _rt(app_conn_factory)

    def unavailable(_claimed, _scope):
        raise VersionUnavailable("legacy run has no frozen snapshot")

    report = run_tick(
        queue=queue,
        run_store=run_store,
        outbox=outbox,
        driver=unavailable,
        dispatcher=lambda ref: ref,
        scope=scope_a,
        worker_id="tick-version",
    )

    row = pg_admin.execute(
        "SELECT status, termination_reason FROM graph_runs WHERE run_id = %s", (run_id,)
    ).fetchone()
    assert report.completed == (run_id,)
    assert row["status"] == "failed"
    assert row["termination_reason"] == "version_unavailable"


def test_build_tick_runtime_runs_per_tenant(
    _seed, pg_admin, app_conn_factory, admin_conn_factory, scope_a
):
    """composition.build_tick_runtime — 테넌트별 GucTenantScope 순회 구동(seam driver 완료)."""
    from src.infrastructure.composition import build_tick_runtime

    from test.builders import make_identity
    from test.support.static_policy_provider import StaticPolicyProvider

    run_id = str(uuid.uuid4())
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        run_id=run_id,
        actor_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        model_name="gpt-4o-mini",
        policy_version="static-v1",
        tool_registry_version="static-v1",
        model_policy_version="static-v1",
    )
    policy = replace(
        StaticPolicyProvider().snapshot_for(identity),
        allowed_tools={"grant_api_fetch": "R1"},
    )
    PostgresRunStateStore(app_conn_factory).create(
        identity,
        policy,
        scope_a,
        capability="mon03",
    )
    pg_admin.execute(
        "INSERT INTO tenants(id, name) VALUES (%s, 'B')",
        (DB_TENANT_B,),
    )

    class RetentionSweeper:
        def sweep_expired(self, tenant_id: str) -> int:
            if tenant_id == DB_TENANT_A:
                raise RuntimeError("retention store temporarily unavailable")
            return 2

    # PLAN_44 Phase 3: 기본 capability driver는 에이전트 층과 함께 제거됐다. 이 테스트가
    # 지키는 불변식은 *테넌트별 GucTenantScope 순회 구동과 스위퍼 오류 격리*이므로,
    # 구동 수단은 seam driver로 주입한다(PLAN_45가 실 driver를 다시 공급한다).
    runner = build_tick_runtime(
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        worker_id="tick-local",
        memory_sweeper=RetentionSweeper(),
        driver=lambda c, s: DriveOutcome(done=True, event_name="context_loaded"),
    )
    assert runner is not None
    report = runner()
    assert run_id in report["completed"]
    assert report["tenants"] == 2
    assert report["soft_memory_retention_configured"] is True
    assert report["soft_memory_expired"] == 2
    assert report["soft_memory_errors"] == [DB_TENANT_A]
    assert report["errors"] == [f"soft-memory-retention:{DB_TENANT_A}"]


def test_build_tick_runtime_drains_golden_jobs_after_live_with_bounds(
    _seed, pg_admin, app_conn_factory, admin_conn_factory
):
    from src.infrastructure.composition import build_tick_runtime

    _seed_run(pg_admin)
    events: list[str] = []
    deadlines = []
    sequence = 0

    class GoldenRuntime:
        def __init__(self, tenant_id: str) -> None:
            self.tenant_id = tenant_id

        def run_next(self, *, worker_id, deadline_at):
            nonlocal sequence
            sequence += 1
            events.append(f"golden:{self.tenant_id}:{sequence}")
            deadlines.append(deadline_at)
            return SimpleNamespace(
                job_id=f"00000000-0000-4000-8000-{sequence:012d}",
                status="completed",
                eval_run=SimpleNamespace(
                    eval_run_id=f"eval:{sequence}",
                    evidence_ref=f"eval-evidence:{sequence}",
                ),
                error_code=None,
            )

        def close(self):
            events.append(f"close:{self.tenant_id}")

    def live_driver(_claimed, scope):
        events.append(f"live:{scope.tenant_id}")
        return DriveOutcome(True, "done")

    runner = build_tick_runtime(
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        driver=live_driver,
        dispatcher=lambda ref: ref,
        artifact_resolver=object(),  # type: ignore[arg-type]
        golden_eval_runtime_factory=GoldenRuntime,
        golden_eval_limit=2,
        golden_eval_global_limit=5,
        golden_eval_drain_seconds=120,
    )

    assert runner is not None
    report = runner()
    assert events.index(f"live:{DB_TENANT_A}") < events.index(f"golden:{DB_TENANT_A}:1")
    assert sequence == 2
    assert events.count(f"close:{DB_TENANT_A}") == 2
    assert all(deadline.utcoffset() is not None for deadline in deadlines)
    assert all(deadline > datetime.now(UTC) for deadline in deadlines)
    assert report["golden_eval_configured"] is True
    assert report["golden_eval_per_tenant_limit"] == 2
    assert report["golden_eval_global_limit"] == 5
    assert [item["status"] for item in report["golden_eval_outcomes"]] == [
        "completed",
        "completed",
    ]
    assert report["golden_eval_errors"] == []


def test_build_tick_runtime_enforces_global_golden_job_cap(
    _seed, app_conn_factory, admin_conn_factory, monkeypatch
):
    import src.infrastructure.composition as composition

    calls: list[str] = []

    class GoldenRuntime:
        def __init__(self, tenant_id: str) -> None:
            self.tenant_id = tenant_id

        def run_next(self, **_kwargs):
            calls.append(self.tenant_id)
            return SimpleNamespace(
                job_id="00000000-0000-4000-8000-000000000001",
                status="failed",
                eval_run=None,
                error_code="provider_error",
            )

        def close(self):
            return None

    monkeypatch.setattr(
        composition.config,
        "_list_tenant_ids",
        lambda _factory: [DB_TENANT_A, "22222222-2222-2222-2222-222222222222"],
    )
    runner = composition.build_tick_runtime(
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        driver=lambda _claimed, _scope: DriveOutcome(True, "done"),
        dispatcher=lambda ref: ref,
        artifact_resolver=object(),  # type: ignore[arg-type]
        golden_eval_runtime_factory=GoldenRuntime,
        golden_eval_limit=3,
        golden_eval_global_limit=1,
        golden_eval_drain_seconds=120,
    )

    assert runner is not None
    report = runner()
    assert len(calls) == 1
    assert len(report["golden_eval_outcomes"]) == 1
    assert report["golden_eval_outcomes"][0]["error_code"] == "provider_error"
    assert len(report["golden_eval_errors"]) == 1
    assert report["errors"] == [f"golden:{calls[0]}"]


def test_tenant_without_a_queued_golden_job_does_not_use_up_the_global_cap(
    _seed, app_conn_factory, admin_conn_factory, monkeypatch
):
    """빈 테넌트가 먼저 돌아도 작업이 있는 테넌트가 같은 tick에서 처리된다(2026-10-11 결함)."""
    import src.infrastructure.composition as composition

    tenant_b = "22222222-2222-2222-2222-222222222222"
    calls: list[str] = []

    class GoldenRuntime:
        def __init__(self, tenant_id: str) -> None:
            self.tenant_id = tenant_id

        def run_next(self, **_kwargs):
            calls.append(self.tenant_id)
            if self.tenant_id == tenant_b:
                return None
            return SimpleNamespace(
                job_id="00000000-0000-4000-8000-000000000002",
                status="completed",
                eval_run=None,
                error_code=None,
            )

        def close(self):
            return None

    monkeypatch.setattr(
        composition.config, "_list_tenant_ids", lambda _factory: [tenant_b, DB_TENANT_A]
    )
    # 공정성 회전은 현재 시각으로 순서를 바꾼다. 빈 테넌트가 먼저 오는 순서를 고정한다.
    import src.infrastructure.composition.runtime as runtime_module

    monkeypatch.setattr(
        runtime_module, "rotate_tenants_for_fairness", lambda tenants, **_kw: list(tenants)
    )
    runner = composition.build_tick_runtime(
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        driver=lambda _claimed, _scope: DriveOutcome(True, "done"),
        dispatcher=lambda ref: ref,
        artifact_resolver=object(),  # type: ignore[arg-type]
        golden_eval_runtime_factory=GoldenRuntime,
        golden_eval_limit=3,
        golden_eval_global_limit=1,
        golden_eval_drain_seconds=120,
    )

    assert runner is not None
    report = runner()
    assert calls == [tenant_b, DB_TENANT_A]
    assert [(o["tenant_id"], o["status"]) for o in report["golden_eval_outcomes"]] == [
        (DB_TENANT_A, "completed")
    ]
    assert report["golden_eval_attempts"] == 1


def test_build_tick_runtime_counts_failed_golden_runtime_construction_against_global_cap(
    _seed, app_conn_factory, admin_conn_factory, monkeypatch
):
    import src.infrastructure.composition as composition

    calls: list[str] = []

    def failing_factory(tenant_id: str):
        calls.append(tenant_id)
        raise RuntimeError("provider unavailable")

    monkeypatch.setattr(
        composition.config,
        "_list_tenant_ids",
        lambda _factory: [DB_TENANT_A, "22222222-2222-2222-2222-222222222222"],
    )
    runner = composition.build_tick_runtime(
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        driver=lambda _claimed, _scope: DriveOutcome(True, "done"),
        dispatcher=lambda ref: ref,
        artifact_resolver=object(),  # type: ignore[arg-type]
        golden_eval_runtime_factory=failing_factory,
        golden_eval_limit=3,
        golden_eval_global_limit=1,
        golden_eval_drain_seconds=120,
    )

    assert runner is not None
    report = runner()
    assert len(calls) == 1
    assert report["golden_eval_attempts"] == 1
    assert report["golden_eval_outcomes"] == []
    assert len(report["golden_eval_errors"]) == 1


def test_build_tick_runtime_drains_bounded_deep_agent_jobs_per_tenant(
    _seed, app_conn_factory, admin_conn_factory
):
    from src.infrastructure.composition import build_tick_runtime

    class DeepRuntime:
        def __init__(self):
            self.calls: list[tuple[str, str]] = []

        def run_next(self, *, worker_id, scope):
            self.calls.append((worker_id, scope.tenant_id))
            sequence = len(self.calls)
            return SimpleNamespace(
                job_id=f"00000000-0000-4000-8000-{sequence:012d}",
                status="completed",
                result_ref=f"storage:deep/{sequence}.json",
                error_code=None,
            )

    deep_runtime = DeepRuntime()
    runner = build_tick_runtime(
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        driver=lambda _claimed, _scope: DriveOutcome(True, "done"),
        dispatcher=lambda ref: ref,
        worker_id="tick-bounded",
        deep_agent_runtime=deep_runtime,
        deep_agent_limit=2,
        deep_agent_global_limit=2,
    )

    assert runner is not None
    report = runner()
    assert len(deep_runtime.calls) == 2
    assert report["deep_agent_advanced"] == [
        "00000000-0000-4000-8000-000000000001",
        "00000000-0000-4000-8000-000000000002",
    ]
    assert report["deep_agent_completed"] == report["deep_agent_advanced"]


def test_build_tick_runtime_drains_child_even_when_outer_driver_fails(
    _seed, pg_admin, app_conn_factory, admin_conn_factory
):
    from src.infrastructure.composition import build_tick_runtime

    _seed_run(pg_admin)

    class DeepRuntime:
        calls = 0

        def run_next(self, *, worker_id, scope):
            self.calls += 1
            return SimpleNamespace(
                job_id="00000000-0000-4000-8000-000000000099",
                status="completed",
                result_ref="storage:deep/99.json",
                error_code=None,
            )

    def broken_driver(_claimed, _scope):
        raise RuntimeError("poisoned outer run")

    deep_runtime = DeepRuntime()
    runner = build_tick_runtime(
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        driver=broken_driver,
        dispatcher=lambda ref: ref,
        worker_id="tick-outer-error",
        deep_agent_runtime=deep_runtime,
        deep_agent_limit=1,
        deep_agent_global_limit=1,
    )

    assert runner is not None
    report = runner()
    assert deep_runtime.calls == 1
    assert report["deep_agent_completed"] == ["00000000-0000-4000-8000-000000000099"]
    assert report["errors"] == [DB_TENANT_A]


def test_build_tick_runtime_none_without_db(monkeypatch):
    """app DSN 미설정이면 None(/tick 503)."""
    import src.infrastructure.composition as comp

    monkeypatch.setattr(comp.config, "state_db_dsn", lambda: None)
    assert comp.build_tick_runtime() is None


# ─────────────────────────────────────────────────────────────────────────────
# PLAN_45 Phase 3 — 에이전트 런타임 미배선 상태가 **정직해야** 한다.
#
# PLAN_44가 capability driver를 제거하면서 `drive is None`의 의미가 바뀌었다:
# 전에는 "여기서 실 capability driver를 만든다", 지금은 "driver가 없다".
# 라벨은 따라오지 않았다 — 실측(2026-08-14) 결과 `/tick`은 driver가 **하나도 없는데도**
# `driver_kind: "capability"`를 보고했다. 운영자에게 없는 것을 있다고 말하는 신호다.
# ─────────────────────────────────────────────────────────────────────────────


def test_tick_report_does_not_claim_a_capability_driver_that_does_not_exist(
    _seed, app_conn_factory, admin_conn_factory
):
    """🔍 driver 미주입이면 보고도 미배선이라고 말해야 한다."""
    from src.infrastructure.composition import build_tick_runtime

    runner = build_tick_runtime(
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        dispatcher=lambda ref: ref,
        worker_id="tick-unconfigured",
    )
    assert runner is not None

    assert runner()["driver_kind"] == "unconfigured"


def test_injected_driver_is_still_reported_as_injected(_seed, app_conn_factory, admin_conn_factory):
    """대조군 — 라벨이 무조건 unconfigured로 굳지 않았다."""
    from src.infrastructure.composition import build_tick_runtime

    runner = build_tick_runtime(
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        driver=lambda _claimed, _scope: DriveOutcome(True, "done"),
        dispatcher=lambda ref: ref,
        worker_id="tick-injected",
    )
    assert runner is not None

    assert runner()["driver_kind"] == "injected"


def test_driving_a_run_without_an_agent_runtime_names_what_is_missing(
    _seed, pg_admin, app_conn_factory, admin_conn_factory, caplog
):
    """🚨 미배선 상태로 run이 claim되면 **무엇이 없는지** 말해야 한다.

    실측 전 동작: `driver(run, scope)`에서 `TypeError: 'NoneType' object is not callable`.
    run은 재시도로 돌아오지만 로그만 보고는 "에이전트 런타임이 없다"를 알 수 없다.
    """
    from src.domain.errors import AgentRuntimeUnavailable
    from src.infrastructure.composition import build_tick_runtime

    _seed_run(pg_admin)
    runner = build_tick_runtime(
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        dispatcher=lambda ref: ref,
        worker_id="tick-no-driver",
    )
    assert runner is not None

    with caplog.at_level(logging.WARNING):
        report = runner()

    assert report["errors"] == [DB_TENANT_A]  # 테넌트 격리는 그대로
    assert AgentRuntimeUnavailable.__name__ in caplog.text
    assert "PLAN_45" in caplog.text  # 다음 행동을 가리킨다


# ─────────────────────────────────────────────────────────────────────────────
# 에이전트 driver 실배선 — PLAN_45 Phase 3.3
#
# 배선해놓고 테스트가 안 닿으면 배선한 줄 알 뿐이다. 위 `unconfigured` 테스트들은
# state DSN이 없어 에이전트 driver가 **아예 조립되지 않는** 환경을 본다. 여기서는
# DSN을 주어 실제로 조립되는 경로를 지난다.
# ─────────────────────────────────────────────────────────────────────────────


def _with_state_dsn(monkeypatch) -> None:
    """에이전트 driver가 조립되는 환경 — state DSN + 체크포인트 테이블.

    `build_graph_checkpointer`는 평시 콜드스타트에서 DDL을 돌리지 않는다(운영은 배포
    step에서 한 번 돌린다). 테스트 DB에는 그 step이 없어 `checkpoints` 테이블이 없고,
    그대로 두면 run이 모델 근처도 못 가고 `UndefinedTable`로 끝난다 — 배선을 검증하는
    테스트가 배선 이전에서 멈춘다. 그래서 여기서 배포 step을 흉내낸다.
    """
    from test.conftest import _ADMIN_DSN, _APP_DSN

    monkeypatch.setenv("STOREOS_APP_DSN", _APP_DSN)
    _ensure_checkpoint_tables(_ADMIN_DSN)


def _ensure_checkpoint_tables(admin_dsn: str) -> None:
    """배포 step을 흉내낸다 — **admin** 연결로, **테넌트 바인딩 없이** DDL을 돌린다.

    두 겹의 골격 방어를 지나야 한다:
      · "checkpointer setup and tenant-bound runtime connections must be separate"
        — 테넌트 GUC가 걸린 세션에서 DDL 금지
      · 최소권한 `app` 롤은 스키마 DDL 권한이 없다(`permission denied for schema app`)
    둘 다 의도된 설계라 우회하지 않고, 운영 배포 step과 같은 자리에서 만든다.
    """
    from src.infrastructure.runtime.checkpointer import build_graph_checkpointer

    saver = build_graph_checkpointer(admin_dsn, run_setup=True, require_durable=True)
    conn = getattr(saver, "conn", None)
    if conn is not None and not getattr(conn, "closed", False):
        conn.close()


def test_agent_driver_is_wired_when_a_state_dsn_exists(
    _seed, app_conn_factory, admin_conn_factory, monkeypatch
):
    """🔍 DSN이 있으면 `/tick`이 실제로 에이전트 driver를 든다."""
    from src.infrastructure.composition import build_tick_runtime

    _with_state_dsn(monkeypatch)
    runner = build_tick_runtime(
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        dispatcher=lambda ref: ref,
        worker_id="tick-agent",
    )
    assert runner is not None

    assert runner()["driver_kind"] == "agent"


def _create_agent_run(
    app_conn_factory, scope, *, capability: str, store_id: str | None = None
) -> str:
    """제대로 된 run을 만든다 — 스냅샷 없는 bare INSERT는 `VersionUnavailable`로 끝난다.

    `store_id` 는 에이전트 그래프 경로가 요구한다(PLAN_70 Phase 4 · 4.3). 지시 매핑 검사에서
    멈추는 capability 는 매장 없이도 되고, 모델 경계까지 가는 run 은 실제 매장이 있어야 한다.
    매장 행은 호출자가 먼저 만든다(`stores` FK).
    """
    from test.builders import make_identity
    from test.support.static_policy_provider import StaticPolicyProvider

    run_id = str(uuid.uuid4())
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        store_id=store_id,
        run_id=run_id,
        actor_id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        model_name="deepseek-chat",
        policy_version="static-v1",
        tool_registry_version="static-v1",
        model_policy_version="static-v1",
    )
    policy = StaticPolicyProvider().snapshot_for(identity)
    PostgresRunStateStore(app_conn_factory).create(identity, policy, scope, capability=capability)
    return run_id


@pytest.mark.security
def test_a_run_without_a_mapped_instruction_never_reaches_the_model(
    _seed, app_conn_factory, admin_conn_factory, scope_a, monkeypatch, caplog
):
    """🚨 지시가 매핑되지 않은 capability는 모델에 닿기 전에 멈춘다.

    `peo01`은 `outer_graph`·`typed_model`만 선언하므로 지시 매핑이 없다. 여기서 통과하면
    "무엇을 하라고 했는지 아무도 모르는" 실행이 실제로 나간다.
    """
    from src.infrastructure.composition import build_tick_runtime

    _with_state_dsn(monkeypatch)
    _create_agent_run(app_conn_factory, scope_a, capability="peo01")
    runner = build_tick_runtime(
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        dispatcher=lambda ref: ref,
        worker_id="tick-agent-unmapped",
    )
    assert runner is not None

    with caplog.at_level(logging.WARNING):
        runner()

    assert "no agent instruction mapped" in caplog.text
    assert "peo01" in caplog.text


def test_a_mapped_run_reaches_the_model_boundary(
    _seed, pg_admin, app_conn_factory, admin_conn_factory, scope_a, monkeypatch, caplog
):
    """🔍 배선이 살아 있다 — mon03 run이 실제로 모델 경계까지 간다.

    키가 없는 개발 환경이라 게이트웨이가 차단한다. **그 차단에 닿는 것 자체가** 배선이
    조립부터 모델까지 이어져 있다는 증거다(조립만 되고 안 불리는 상태와 구별된다).

    run 에는 실제 매장이 있어야 한다. 매장 ID 없는 run 은 모델에 닿기 전에 거부된다
    (PLAN_70 Phase 4 · 4.3). 아래 시험이 그 거부를 따로 확인한다.
    """
    from src.infrastructure.composition import build_tick_runtime

    from test.conftest import DB_STORE_A

    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s, %s, 'A1')", (DB_STORE_A, DB_TENANT_A)
    )
    _with_state_dsn(monkeypatch)
    _create_agent_run(app_conn_factory, scope_a, capability="mon03", store_id=DB_STORE_A)
    runner = build_tick_runtime(
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        dispatcher=lambda ref: ref,
        worker_id="tick-agent-mapped",
    )
    assert runner is not None

    with caplog.at_level(logging.WARNING):
        runner()

    # 지시는 매핑돼 있으므로 instruction 가드에 걸리지 않는다.
    assert "no agent instruction mapped" not in caplog.text
    # 🔍 정확히 **게이트웨이 차단**에 닿아야 한다. 처음엔 `or "차단" in text`로 넓게 잡았는데,
    # 그 문자열은 예산 가드 메시지("무제한 지출 차단")에도 있어 **모델에 닿지 못한 경우까지
    # 통과**시켰다. 무엇이 막았는지 모르는 통과는 증거가 아니다.
    assert "ModelCallBlocked" in caplog.text
    assert "token_budget" not in caplog.text  # 예산 가드에서 멈춘 게 아니다


@pytest.mark.security
def test_a_storeless_run_is_refused_before_it_reaches_the_model(
    _seed, app_conn_factory, admin_conn_factory, scope_a, monkeypatch, caplog
):
    """🚨 매장 ID 없는 mon03 run 은 모델 경계에 닿기 전에 거부된다 (PLAN_70 Phase 4 · 4.3, 4.8).

    종전에는 `StoreId("None")` 으로 바뀌어 모델 경계까지 갔다. 거부는 재시도 불가 실패이므로
    run 은 종결 실패로 기록되고, 로그에는 예외 종류만 남는다.
    """
    from src.infrastructure.composition import build_tick_runtime

    _with_state_dsn(monkeypatch)
    _create_agent_run(app_conn_factory, scope_a, capability="mon03")
    runner = build_tick_runtime(
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        dispatcher=lambda ref: ref,
        worker_id="tick-agent-storeless",
    )
    assert runner is not None

    with caplog.at_level(logging.WARNING):
        runner()

    assert "TenantScopeViolationError" in caplog.text
    assert "ModelCallBlocked" not in caplog.text


# ── PLAN_70 Phase 3 D-20 · 골든 평가 실행기가 없는 운영 모양 ──────────────────────────────────
#
# 운영 worker(`worker_main.py`)는 `build_tick_runtime` 에 `driver` 도 `golden_eval_runtime_factory`
# 도 넘기지 않는다. 종전에는 그 모양에서 `golden_eval_configured` 가 참으로 나가고 매 tenant 마다
# `golden:<tid>` 오류가 쌓여 `/tick` 이 1분마다 500 이었다.


def test_build_tick_runtime_in_the_production_shape_skips_golden_and_says_why(
    _seed, app_conn_factory, admin_conn_factory
):
    from src.infrastructure.composition import build_tick_runtime

    runner = build_tick_runtime(
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        dispatcher=lambda ref: ref,
        artifact_resolver=object(),  # type: ignore[arg-type]
        worker_id="tick-production-shape",
    )

    assert runner is not None
    report = runner()
    assert report["golden_eval_configured"] is False
    assert report["golden_eval_skipped_reason"] == "golden_runtime_factory_missing"
    assert report["golden_eval_attempts"] == 0
    assert report["golden_eval_outcomes"] == []
    assert report["golden_eval_errors"] == []
    assert [error for error in report["errors"] if str(error).startswith("golden:")] == []
    # PLAN_70 D-03: 주입된 driver 가 없는 운영 모양은 마감 점검기를 스스로 만들고 오류 없이 돈다.
    assert report["grant_deadline_configured"] is True
    assert report["grant_deadline_errors"] == []


def test_build_tick_runtime_with_an_injected_factory_reports_no_skip_reason(
    _seed, app_conn_factory, admin_conn_factory
):
    """양성 대조 - 실행기를 주입하면 구성됨이고 건너뛴 사유가 없다."""
    from src.infrastructure.composition import build_tick_runtime

    class GoldenRuntime:
        def __init__(self, tenant_id: str) -> None:
            self.tenant_id = tenant_id

        def run_next(self, **_kwargs):
            return None

        def close(self):
            return None

    runner = build_tick_runtime(
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        driver=lambda _claimed, _scope: DriveOutcome(True, "done"),
        dispatcher=lambda ref: ref,
        artifact_resolver=object(),  # type: ignore[arg-type]
        golden_eval_runtime_factory=GoldenRuntime,
        golden_eval_drain_seconds=120,
    )

    assert runner is not None
    report = runner()
    assert report["golden_eval_configured"] is True
    assert report["golden_eval_skipped_reason"] is None


def test_build_tick_runtime_logs_where_a_golden_runtime_failure_came_from(
    _seed, app_conn_factory, admin_conn_factory, caplog
):
    """BUG-QA-002 - 같은 `RuntimeError` 라도 어느 자리에서 났는지 로그로 알 수 있다."""
    from src.infrastructure.composition import build_tick_runtime

    def failing_golden_factory(_tenant_id: str):
        raise RuntimeError("provider unavailable")

    runner = build_tick_runtime(
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        driver=lambda _claimed, _scope: DriveOutcome(True, "done"),
        dispatcher=lambda ref: ref,
        artifact_resolver=object(),  # type: ignore[arg-type]
        golden_eval_runtime_factory=failing_golden_factory,
        golden_eval_drain_seconds=120,
    )

    assert runner is not None
    with caplog.at_level(logging.WARNING):
        report = runner()

    assert report["golden_eval_errors"] == [f"{DB_TENANT_A}:RuntimeError"]
    assert "in failing_golden_factory" in caplog.text
    assert "provider unavailable" not in caplog.text


def test_tick_reports_only_terminal_failures_to_the_observability_hook(
    _seed, pg_admin, app_conn_factory, scope_a
):
    """종결 실패만 훅에 알린다. 재시도 예정인 실패와 성공은 알리지 않는다 (P71-C04)."""
    from src.domain.errors import PermissionDenied

    denied = _seed_run(pg_admin)
    queue, run_store, outbox = _rt(app_conn_factory)
    seen: list[str] = []

    def driver(claimed, _scope):
        if claimed.run_id == denied:
            raise PermissionDenied("not allowed")
        return DriveOutcome(done=True, event_name="ok")

    healthy = _seed_run(pg_admin)
    report = run_tick(
        queue=queue,
        run_store=run_store,
        outbox=outbox,
        driver=driver,
        dispatcher=lambda ref: ref,
        scope=scope_a,
        worker_id="tick-hook",
        on_run_failed=lambda run_id, _scope: seen.append(run_id),
    )

    assert denied in report.failed and healthy in report.completed
    assert seen == [denied]


def test_a_failing_observability_hook_does_not_block_tick_settlement(
    _seed, pg_admin, app_conn_factory, scope_a
):
    from src.domain.errors import PermissionDenied

    run_id = _seed_run(pg_admin)
    queue, run_store, outbox = _rt(app_conn_factory)

    def driver(_claimed, _scope):
        raise PermissionDenied("not allowed")

    def broken(_run_id, _scope):
        raise RuntimeError("trace sink down")

    report = run_tick(
        queue=queue,
        run_store=run_store,
        outbox=outbox,
        driver=driver,
        dispatcher=lambda ref: ref,
        scope=scope_a,
        worker_id="tick-hook-broken",
        on_run_failed=broken,
    )

    assert report.failed == (run_id,)
    row = pg_admin.execute(
        "SELECT status, termination_reason FROM graph_runs WHERE run_id = %s", (run_id,)
    ).fetchone()
    assert row["termination_reason"] == "policy_denied"
