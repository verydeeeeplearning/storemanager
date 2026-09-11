"""PLAN_66 RUN-03: durable bounds, crash recovery, isolation and lease fencing."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg.types.json import Jsonb
from src.domain.interfaces.ports import FailureEnvelope, RetryPolicy
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.tick import DriveOutcome, run_tick

from test.conftest import _APP_DSN, DB_STORE_A, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration
TRANSIENT = FailureEnvelope("timeout", True, 999, False, None, None)


def _seed(pg_admin, *, tenant=DB_TENANT_A, store=None):
    run_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO graph_runs(run_id,tenant_id,store_id,status) VALUES (%s,%s,%s,'created')",
        (run_id, tenant, store),
    )
    return run_id


def _due(pg_admin, run_id):
    pg_admin.execute(
        "UPDATE graph_runs SET retry_not_before=now()-interval '1 second' WHERE run_id=%s",
        (run_id,),
    )


def _row(pg_admin, run_id):
    return pg_admin.execute("SELECT * FROM graph_runs WHERE run_id=%s", (run_id,)).fetchone()


def _fail(queue, claim, scope):
    return queue.record_failure(
        claim.run_id,
        scope,
        worker_id=claim.lease_owner,
        run_version=claim.run_version,
        failure=TRANSIENT,
    )


def test_retry_not_before_survives_adapter_replacement_and_freezes_policy(
    seed_tenants,
    pg_admin,
    app_conn_factory,
    scope_a,
):
    run_id = _seed(pg_admin)
    queue = PostgresRunQueue(
        app_conn_factory,
        outer_retry_policy=RetryPolicy(
            max_retries=1,
            backoff_ms=1000,
        ),
    )
    [first] = queue.claim_due("first", scope_a)
    assert _fail(queue, first, scope_a).retry_count == 1
    changed = PostgresRunQueue(
        app_conn_factory,
        outer_retry_policy=RetryPolicy(
            max_retries=10,
            backoff_ms=1000,
        ),
    )
    assert changed.claim_due("second", scope_a) == ()
    assert _row(pg_admin, run_id)["outer_retry_policy"]["max_retries"] == 1
    _due(pg_admin, run_id)
    [second] = changed.claim_due("second", scope_a)
    result = _fail(changed, second, scope_a)
    assert result.terminal and result.retry_count == 2
    assert _row(pg_admin, run_id)["status"] == "timed_out"
    assert changed.claim_due("third", scope_a) == ()


def test_failure_reporting_rejects_duplicate_stale_and_cross_tenant_authority(
    seed_tenants,
    pg_admin,
    app_conn_factory,
    scope_a,
):
    run_id = _seed(pg_admin)
    queue = PostgresRunQueue(app_conn_factory)
    [first] = queue.claim_due("first", scope_a)
    assert _fail(queue, first, GucTenantScope(DB_TENANT_B)) is None
    assert _fail(queue, first, scope_a).retry_count == 1
    assert _fail(queue, first, scope_a) is None
    _due(pg_admin, run_id)
    [second] = queue.claim_due("second", scope_a)
    assert _fail(queue, first, scope_a) is None
    current = _row(pg_admin, run_id)
    assert current["outer_failure_count"] == 1
    assert current["lease_owner"] == "second"
    assert current["run_version"] == second.run_version


def test_stop_guard_wins_over_failure_and_expired_lease_recovery(
    seed_tenants,
    pg_admin,
    app_conn_factory,
    scope_a,
):
    run_id = _seed(pg_admin)
    queue = PostgresRunQueue(app_conn_factory)
    [claim] = queue.claim_due("first", scope_a)
    pg_admin.execute(
        "UPDATE graph_runs SET stop_requested_at=now(),stop_reason='owner_request',"
        "stop_requested_by='owner',stop_requested_run_version=run_version WHERE run_id=%s",
        (run_id,),
    )
    assert _fail(queue, claim, scope_a) is None
    pg_admin.execute(
        "UPDATE graph_runs SET lease_expires_at=now()-interval '10 minutes' WHERE run_id=%s",
        (run_id,),
    )
    assert queue.claim_due("second", scope_a) == ()
    row = _row(pg_admin, run_id)
    assert row["status"] == "cancelled"
    assert row["outer_failure_count"] == 0
    assert row["stop_consumed_at"] is not None


def test_failure_checkpoint_and_disposition_roll_back_together(
    seed_tenants,
    pg_admin,
    app_conn_factory,
    scope_a,
    monkeypatch,
):
    run_id = _seed(pg_admin)
    queue = PostgresRunQueue(app_conn_factory)
    [claim] = queue.claim_due("first", scope_a)
    original = queue._record_failure_locked

    def lost_transaction(*args, **kwargs):
        original(*args, **kwargs)
        raise psycopg.OperationalError("synthetic transaction failure")

    monkeypatch.setattr(queue, "_record_failure_locked", lost_transaction)
    with pytest.raises(psycopg.OperationalError):
        _fail(queue, claim, scope_a)
    row = _row(pg_admin, run_id)
    assert row["outer_failure_count"] == 0
    assert row["lease_owner"] == "first"
    assert PostgresRunStateStore(app_conn_factory).checkpoints(run_id, scope_a) == []


def test_old_store_failure_allows_next_store_and_outbox_in_same_tick(
    seed_tenants,
    pg_admin,
    app_conn_factory,
    scope_a,
):
    store2 = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'second')",
        (store2, DB_TENANT_A),
    )
    broken = _seed(pg_admin, store=DB_STORE_A)
    healthy = _seed(pg_admin, store=store2)
    pg_admin.execute(
        "UPDATE graph_runs SET created_at=now()-interval '1 day' WHERE run_id=%s",
        (broken,),
    )
    outbox = OutboxService(app_conn_factory)
    outbox.enqueue(
        idempotency_key="retry-isolation", job_type="notify", payload_ref="ref", scope=scope_a
    )
    effects = []

    def driver(run, scope):
        if run.run_id == broken:
            raise TimeoutError("private response")
        return DriveOutcome(True, "healthy.done")

    report = run_tick(
        queue=PostgresRunQueue(app_conn_factory),
        run_store=PostgresRunStateStore(app_conn_factory),
        outbox=outbox,
        driver=driver,
        dispatcher=lambda ref: effects.append(ref) or "result",
        scope=scope_a,
        worker_id="worker",
        limit=2,
    )
    assert report.driven == (broken, healthy)
    assert report.completed == (healthy,)
    assert report.retry_scheduled == (broken,)
    assert report.dispatched == 1 and effects == ["ref"]
    assert _row(pg_admin, broken)["last_failure"]["retry_count"] == 1
    assert "private" not in json.dumps(_row(pg_admin, broken)["last_failure"])


def _fresh_process_attempt(dsn, run_id, mode):
    """No setup/DDL here: exercise the durable queue in a replacement interpreter."""
    queue = PostgresRunQueue(lambda: psycopg.connect(dsn))
    scope = GucTenantScope(DB_TENANT_A)
    claims = queue.claim_due("process", scope)
    if not claims:
        print("unclaimable")
        return
    [claim] = claims
    assert claim.run_id == run_id
    if mode == "crash":
        os._exit(41)
    result = _fail(queue, claim, scope)
    print(json.dumps({"count": result.retry_count, "terminal": result.terminal}))


@pytest.mark.parametrize("mode", ["failure", "crash"])
def test_failure_and_hard_exit_bounds_survive_fresh_processes(
    seed_tenants,
    pg_admin,
    app_conn_factory,
    scope_a,
    mode,
):
    run_id = _seed(pg_admin)
    # Freeze a smaller allowance, then replace with processes using deployment defaults.
    queue = PostgresRunQueue(
        app_conn_factory,
        outer_retry_policy=RetryPolicy(
            max_retries=2,
            backoff_ms=1000,
        ),
    )
    [initial] = queue.claim_due("setup", scope_a)
    assert queue.release(run_id, scope_a, worker_id="setup", run_version=initial.run_version)
    program = (
        "import sys; from test.integration.test_outer_run_retry_pg import _fresh_process_attempt; "
        "_fresh_process_attempt(*sys.argv[1:])"
    )
    for attempt in range(3):
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-c", program, _APP_DSN, run_id, mode],
            cwd=Path(__file__).resolve().parents[2],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=45,
            check=False,
        )
        assert result.returncode == (41 if mode == "crash" else 0), result.stderr
        if mode == "crash":
            pg_admin.execute(
                "UPDATE graph_runs SET lease_expires_at=now()-interval '10 minutes' "
                "WHERE run_id=%s",
                (run_id,),
            )
        else:
            assert json.loads(result.stdout)["count"] == attempt + 1
            _due(pg_admin, run_id)
    assert queue.claim_due("after-exhaustion", scope_a) == ()
    row = _row(pg_admin, run_id)
    assert row["outer_failure_count"] == 3
    assert row["status"] == "timed_out"
    checkpoints = PostgresRunStateStore(app_conn_factory).checkpoints(run_id, scope_a)
    assert len(checkpoints) == 3


def test_policy_and_count_cannot_be_reset_after_freeze(
    seed_tenants,
    pg_admin,
    app_conn_factory,
    scope_a,
):
    run_id = _seed(pg_admin)
    queue = PostgresRunQueue(app_conn_factory)
    [claim] = queue.claim_due("first", scope_a)
    assert _fail(queue, claim, scope_a)
    with app_conn_factory() as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            scope_a.apply(conn)
            conn.execute(
                "UPDATE graph_runs SET outer_retry_policy=%s WHERE run_id=%s",
                (Jsonb({"max_retries": 10}), run_id),
            )
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            scope_a.apply(conn)
            conn.execute("UPDATE graph_runs SET outer_failure_count=0 WHERE run_id=%s", (run_id,))


def test_composition_failed_attempt_consumes_cross_tenant_global_limit(
    seed_tenants,
    pg_admin,
    app_conn_factory,
    admin_conn_factory,
    monkeypatch,
):
    import src.infrastructure.composition as composition

    broken = _seed(pg_admin)
    healthy = _seed(pg_admin, tenant=DB_TENANT_B)
    monkeypatch.setenv("TICK_LIVE_RUNS_PER_REQUEST", "1")
    monkeypatch.setattr(
        composition.config, "_list_tenant_ids", lambda _: [DB_TENANT_A, DB_TENANT_B]
    )
    monkeypatch.setattr(composition.runtime, "rotate_tenants_for_fairness", lambda tids, **_: tids)

    def driver(run, scope):
        raise TimeoutError("private response")

    runner = composition.build_tick_runtime(
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        driver=driver,
        dispatcher=lambda ref: ref,
    )
    report = runner()
    assert report["outer_driven"] == [broken]
    assert report["outer_retry_scheduled"] == [broken]
    assert _row(pg_admin, healthy)["lease_owner"] is None
