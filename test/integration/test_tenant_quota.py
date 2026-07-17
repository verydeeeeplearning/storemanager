"""PLAN_08 daily tenant run-cap: durable pre-driver admission and safe status API."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.control_plane import PostgresControlPlaneService
from src.infrastructure.api.main import create_app
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.tenant_quota import PostgresTenantRunQuota
from src.infrastructure.runtime.tick import DriveOutcome, run_tick

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = [pytest.mark.integration, pytest.mark.security]

_OWNER_A = "quota-owner-a"
_HQ_A = "quota-hq-a"
_MANAGER_A = "quota-manager-a"
_OWNER_B = "quota-owner-b"


@pytest.fixture
def _seed(pg_admin):
    pg_admin.execute(
        "INSERT INTO tenants(id, name) VALUES (%s, 'A'), (%s, 'B')",
        (DB_TENANT_A, DB_TENANT_B),
    )
    pg_admin.execute(
        "INSERT INTO stores(id, tenant_id, name) VALUES (%s,%s,'A'), (%s,%s,'B')",
        (DB_STORE_A, DB_TENANT_A, DB_STORE_B, DB_TENANT_B),
    )
    for tenant_id, user_id, store_id, role in (
        (DB_TENANT_A, _OWNER_A, DB_STORE_A, "owner"),
        (DB_TENANT_A, _HQ_A, None, "hq_admin"),
        (DB_TENANT_A, _MANAGER_A, DB_STORE_A, "store_manager"),
        (DB_TENANT_B, _OWNER_B, DB_STORE_B, "owner"),
    ):
        pg_admin.execute(
            "INSERT INTO tenant_memberships(id, tenant_id, user_id, store_id, role, status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant_id, user_id, store_id, role),
        )


def _seed_run(pg_admin, tenant_id: str) -> str:
    run_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id, tenant_id, run_version, status) VALUES (%s,%s,0,'created')",
        (run_id, tenant_id),
    )
    return run_id


def _set_cap(pg_admin, tenant_id: str, cap: int) -> None:
    pg_admin.execute(
        "INSERT INTO tenant_policies(tenant_id, max_runs_per_day) VALUES (%s,%s) "
        "ON CONFLICT (tenant_id) DO UPDATE SET max_runs_per_day=EXCLUDED.max_runs_per_day",
        (tenant_id, cap),
    )


def _runtime(app_conn_factory):
    return (
        PostgresRunQueue(app_conn_factory),
        PostgresRunStateStore(app_conn_factory),
        OutboxService(app_conn_factory),
        PostgresTenantRunQuota(app_conn_factory),
    )


def test_daily_cap_denies_before_driver_releases_run_and_isolates_tenants(
    _seed, pg_admin, app_conn_factory, admin_conn_factory, monkeypatch
):
    from src.infrastructure.composition import build_tick_runtime

    _set_cap(pg_admin, DB_TENANT_A, 1)
    _set_cap(pg_admin, DB_TENANT_B, 1)
    runs_a = {_seed_run(pg_admin, DB_TENANT_A), _seed_run(pg_admin, DB_TENANT_A)}
    run_b = _seed_run(pg_admin, DB_TENANT_B)
    calls: list[tuple[str, str]] = []

    def driver(claimed, scope):
        calls.append((scope.tenant_id, claimed.run_id))
        return DriveOutcome(done=True, event_name="quota_test")

    runner = build_tick_runtime(
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        driver=driver,
        dispatcher=lambda _ref: pytest.fail("quota test must not dispatch an outbox job"),
        worker_id="quota-tick",
    )
    assert runner is not None
    # Keep tenant A first so the global one-live-run budget is deterministic.
    monkeypatch.setattr("time.time", lambda: 0.0)
    first = runner()

    called_a = {run_id for tenant_id, run_id in calls if tenant_id == DB_TENANT_A}
    assert len(called_a) == 1
    assert (DB_TENANT_B, run_b) not in calls
    assert first["outer_driven"] == [next(iter(called_a))]

    # On the next request A's remaining row is quota-denied without consuming
    # the live graph budget, so tenant B still runs in the same request.
    report = runner()
    assert (DB_TENANT_B, run_b) in calls
    denied_id = next(iter(runs_a - called_a))
    assert report["quota_denied"] == [denied_id]
    assert pg_admin.execute(
        "SELECT status, lease_owner FROM graph_runs WHERE run_id=%s", (denied_id,)
    ).fetchone() == {"status": "created", "lease_owner": None}
    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM graph_checkpoints WHERE run_id=%s", (denied_id,)
        ).fetchone()["count"]
        == 0
    )
    assert pg_admin.execute("SELECT count(*) AS count FROM outbox").fetchone()["count"] == 0

    scope_a = GucTenantScope(DB_TENANT_A)
    queue, _, _, _ = _runtime(app_conn_factory)
    [claim] = queue.claim_due("quota-check", scope_a)
    assert claim.run_id == denied_id  # denial leaves the run immediately claimable
    assert queue.release(denied_id, scope_a, worker_id="quota-check", run_version=claim.run_version)

    third = runner()
    assert third["quota_denied"] == [denied_id]
    assert len(calls) == 2  # A allowed run + B run only; denied run never enters driver
    assert (
        pg_admin.execute(
            "SELECT runs_started FROM tenant_daily_run_usage "
            "WHERE tenant_id=%s AND usage_date=timezone('Asia/Seoul', now())::date",
            (DB_TENANT_A,),
        ).fetchone()["runs_started"]
        == 1
    )
    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM tenant_run_quota_charges WHERE tenant_id=%s",
            (DB_TENANT_A,),
        ).fetchone()["count"]
        == 1
    )


def test_retry_or_resume_of_one_run_is_charged_once(_seed, pg_admin, app_conn_factory):
    _set_cap(pg_admin, DB_TENANT_A, 1)
    run_id = _seed_run(pg_admin, DB_TENANT_A)
    scope_a = GucTenantScope(DB_TENANT_A)
    queue, run_store, outbox, quota = _runtime(app_conn_factory)
    outcomes = iter(
        (
            DriveOutcome(done=False, event_name="partial"),
            DriveOutcome(done=True, event_name="done"),
        )
    )
    calls: list[str] = []

    def driver(claimed, _scope):
        calls.append(claimed.run_id)
        return next(outcomes)

    first = run_tick(
        queue=queue,
        run_store=run_store,
        outbox=outbox,
        quota=quota,
        driver=driver,
        dispatcher=lambda _ref: pytest.fail("no outbox job is expected"),
        scope=scope_a,
        worker_id="quota-a",
    )
    second = run_tick(
        queue=queue,
        run_store=run_store,
        outbox=outbox,
        quota=quota,
        driver=driver,
        dispatcher=lambda _ref: pytest.fail("no outbox job is expected"),
        scope=scope_a,
        worker_id="quota-b",
    )

    assert first.quota_denied == second.quota_denied == ()
    assert calls == [run_id, run_id]
    assert second.completed == (run_id,)
    assert (
        pg_admin.execute(
            "SELECT runs_started FROM tenant_daily_run_usage "
            "WHERE tenant_id=%s AND usage_date=timezone('Asia/Seoul', now())::date",
            (DB_TENANT_A,),
        ).fetchone()["runs_started"]
        == 1
    )
    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM tenant_run_quota_charges "
            "WHERE tenant_id=%s AND run_id=%s",
            (DB_TENANT_A, run_id),
        ).fetchone()["count"]
        == 1
    )


def test_concurrent_new_runs_cannot_overdraw_tenant_daily_cap(_seed, pg_admin, app_conn_factory):
    _set_cap(pg_admin, DB_TENANT_A, 1)
    run_ids = (_seed_run(pg_admin, DB_TENANT_A), _seed_run(pg_admin, DB_TENANT_A))
    quota = PostgresTenantRunQuota(app_conn_factory)
    scope_a = GucTenantScope(DB_TENANT_A)

    with ThreadPoolExecutor(max_workers=2) as pool:
        reservations = tuple(pool.map(lambda run_id: quota.reserve(run_id, scope_a), run_ids))

    assert [item.allowed for item in reservations].count(True) == 1
    assert [item.allowed for item in reservations].count(False) == 1
    assert (
        pg_admin.execute(
            "SELECT runs_started FROM tenant_daily_run_usage "
            "WHERE tenant_id=%s AND usage_date=timezone('Asia/Seoul', now())::date",
            (DB_TENANT_A,),
        ).fetchone()["runs_started"]
        == 1
    )
    assert (
        pg_admin.execute(
            "SELECT count(*) AS count FROM tenant_run_quota_charges WHERE tenant_id=%s",
            (DB_TENANT_A,),
        ).fetchone()["count"]
        == 1
    )


def test_quota_status_is_tenant_admin_only_and_cost_observation_is_unavailable(
    _seed, pg_admin, app_conn_factory
):
    _set_cap(pg_admin, DB_TENANT_A, 3)
    pg_admin.execute(
        "UPDATE tenant_policies SET monthly_model_budget_krw=120000 WHERE tenant_id=%s",
        (DB_TENANT_A,),
    )
    quota = PostgresTenantRunQuota(app_conn_factory)
    quota.reserve(_seed_run(pg_admin, DB_TENANT_A), GucTenantScope(DB_TENANT_A))
    identities = {
        "owner-a": ProductIdentity(DB_TENANT_A, _OWNER_A, "owner", DB_STORE_A),
        "hq-a": ProductIdentity(DB_TENANT_A, _HQ_A, "hq_admin"),
        "manager-a": ProductIdentity(DB_TENANT_A, _MANAGER_A, "store_manager", DB_STORE_A),
        "owner-b": ProductIdentity(DB_TENANT_B, _OWNER_B, "owner", DB_STORE_B),
    }
    app = create_app(
        readiness_probe=lambda: [],
        tick_runner=lambda: {},
        product_identity_resolver=lambda token: identities[token],
        control_plane_service=PostgresControlPlaneService(app_conn_factory),
    )
    client = TestClient(app)

    owner = client.get("/v1/control/quota-status", headers={"Authorization": "Bearer owner-a"})
    assert owner.status_code == 200
    quota_payload = owner.json()["quota"]
    assert quota_payload["max_runs_per_day"] == 3
    assert quota_payload["runs_started_today"] == 1
    assert quota_payload["remaining_runs_today"] == 2
    assert quota_payload["monthly_model_budget_observation"] == {
        "status": "unavailable",
        "used_krw": None,
        "remaining_krw": None,
    }
    assert (
        client.get("/v1/control/quota-status", headers={"Authorization": "Bearer hq-a"}).status_code
        == 200
    )
    assert (
        client.get(
            "/v1/control/quota-status", headers={"Authorization": "Bearer manager-a"}
        ).status_code
        == 403
    )
    other = client.get("/v1/control/quota-status", headers={"Authorization": "Bearer owner-b"})
    assert other.status_code == 200
    assert other.json()["quota"]["runs_started_today"] == 0
