"""Real queue/checkpointer settlement faults and measured worker replacement."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import asdict, replace
from pathlib import Path
from typing import TypedDict
from uuid import uuid4

import psycopg
import pytest
from langgraph.graph import END, START, StateGraph
from src.infrastructure.agents.tick_driver import AgentGraphDriver
from src.infrastructure.kernel.run_queue import DEFAULT_OUTER_RETRY_POLICY, PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.policy.static_policy_provider import StaticPolicyProvider
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer
from src.infrastructure.runtime.tick import DriveOutcome, run_tick

from test.builders import make_identity
from test.conftest import _ADMIN_DSN, _APP_DSN, DB_STORE_A, DB_TENANT_A

pytestmark = pytest.mark.integration
_ROOT = Path(__file__).resolve().parents[2]


class _State(TypedDict, total=False):
    run_id: str
    done: bool


def _create(factory, scope, *, store_id=DB_STORE_A):
    run_id = str(uuid4())
    identity = make_identity(
        tenant_id=scope.tenant_id,
        store_id=store_id,
        run_id=run_id,
        model_name="deepseek-chat",
        policy_version="static-v1",
        tool_registry_version="static-v1",
        model_policy_version="static-v1",
    )
    PostgresRunStateStore(factory).create(
        identity, StaticPolicyProvider().snapshot_for(identity), scope, capability="mon03"
    )
    return run_id


def _row(admin, run_id):
    return admin.execute(
        "SELECT run_id,status,run_version,lease_owner,outer_failure_count,"
        "termination_reason,retry_not_before,last_failure_at FROM graph_runs WHERE run_id=%s",
        (run_id,),
    ).fetchone()


@pytest.mark.parametrize("reason", ["completed", "waiting_approval", "running"])
def test_audit_failure_rolls_back_queue_transition_and_retries_one_attempt(
    seed_tenants,
    pg_admin,
    app_conn_factory,
    scope_a,
    reason,
):
    broken = _create(app_conn_factory, scope_a)
    healthy = _create(app_conn_factory, scope_a)

    class AuditFailureConnection(psycopg.Connection):
        def execute(self, query, params=None, **kwargs):
            if isinstance(query, str) and query.startswith("INSERT INTO graph_checkpoints"):
                if params[0] == broken and params[2] == "settlement.test":
                    raise psycopg.OperationalError("private audit write failure")
            return super().execute(query, params, **kwargs)

    queue = PostgresRunQueue(lambda: AuditFailureConnection.connect(_APP_DSN))
    outbox = OutboxService(app_conn_factory)
    outbox.enqueue(
        idempotency_key="settlement:notify",
        job_type="notify",
        payload_ref="synthetic:notification",
        scope=scope_a,
    )
    effects = []
    report = run_tick(
        queue=queue,
        run_store=PostgresRunStateStore(app_conn_factory),
        outbox=outbox,
        driver=lambda run, _: DriveOutcome(
            run.run_id == healthy or reason == "completed",
            "settlement.test",
            termination_reason="completed" if run.run_id == healthy else reason,
        ),
        dispatcher=lambda ref: effects.append(ref) or "synthetic:receipt",
        scope=scope_a,
        worker_id="settlement-worker",
        limit=2,
    )
    assert report.driven == (broken, healthy)
    assert report.retry_scheduled == (broken,)
    assert report.completed == report.advanced == (healthy,)
    assert report.dispatched == 1 and effects == ["synthetic:notification"]
    row = _row(pg_admin, broken)
    assert row["status"] == "created" and row["outer_failure_count"] == 1
    assert row["lease_owner"] is None and row["retry_not_before"] is not None
    assert PostgresRunStateStore(app_conn_factory).checkpoints(broken, scope_a) == [
        "runtime.run_failure.retry_scheduled"
    ]


def test_lost_settlement_commit_response_keeps_one_audit_and_does_not_replay(
    seed_tenants,
    pg_admin,
    app_conn_factory,
    scope_a,
):
    broken, healthy = _create(app_conn_factory, scope_a), _create(app_conn_factory, scope_a)

    class LostResponseQueue(PostgresRunQueue):
        def settle(self, run_id, *args, **kwargs):
            result = super().settle(run_id, *args, **kwargs)
            if run_id == broken:
                raise psycopg.OperationalError("private lost commit response")
            return result

    calls = []

    def driver(run, _scope):
        calls.append(run.run_id)
        return DriveOutcome(True, "settlement.done")

    report = run_tick(
        queue=LostResponseQueue(app_conn_factory),
        run_store=PostgresRunStateStore(app_conn_factory),
        outbox=OutboxService(app_conn_factory),
        driver=driver,
        dispatcher=lambda _: "synthetic:unused",
        scope=scope_a,
        worker_id="lost-response",
        limit=2,
    )
    assert report.lease_lost == (broken,)
    assert report.completed == (healthy,)
    assert _row(pg_admin, broken)["status"] == "completed"
    assert PostgresRunStateStore(app_conn_factory).checkpoints(broken, scope_a) == [
        "settlement.done"
    ]
    assert PostgresRunQueue(app_conn_factory).claim_due("replacement", scope_a) == ()
    assert calls == [broken, healthy]


@pytest.mark.parametrize("fence", ["tenant", "owner", "version", "expired", "stop"])
def test_atomic_settlement_rejects_stale_or_unauthorized_claim_without_audit(
    seed_tenants,
    pg_admin,
    app_conn_factory,
    scope_a,
    fence,
):
    from test.conftest import DB_TENANT_B

    run_id = _create(app_conn_factory, scope_a)
    queue = PostgresRunQueue(app_conn_factory)
    [claim] = queue.claim_due("owner", scope_a)
    if fence == "expired":
        pg_admin.execute("UPDATE graph_runs SET lease_expires_at=now() WHERE run_id=%s", (run_id,))
    if fence == "stop":
        pg_admin.execute(
            "UPDATE graph_runs SET stop_requested_at=now(),stop_requested_run_version=%s, "
            "stop_reason='runtime.test.stop',stop_requested_by='runtime-test-operator' "
            "WHERE run_id=%s",
            (claim.run_version, run_id),
        )
    before = _row(pg_admin, run_id)
    assert not queue.settle(
        run_id,
        GucTenantScope(DB_TENANT_B) if fence == "tenant" else scope_a,
        worker_id="other" if fence == "owner" else "owner",
        run_version=claim.run_version + int(fence == "version"),
        done=True,
        termination_reason="completed",
        event_name="settlement.forbidden",
    )
    assert _row(pg_admin, run_id) == before
    assert PostgresRunStateStore(app_conn_factory).checkpoints(run_id, scope_a) == []


def _crash_worker(run_id, phase, calls_path):
    scope = GucTenantScope(DB_TENANT_A)

    def factory():
        return psycopg.connect(_APP_DSN)

    class CrashConnection(psycopg.Connection):
        def execute(self, query, params=None, **kwargs):
            if phase == "before_audit" and isinstance(query, str):
                if query.startswith("INSERT INTO graph_checkpoints"):
                    os._exit(41)  # queue UPDATE is still uncommitted
            return super().execute(query, params, **kwargs)

    class CrashQueue(PostgresRunQueue):
        def settle(self, *args, **kwargs):
            result = super().settle(*args, **kwargs)
            if phase == "after_commit":
                os._exit(42)
            return result

    def work(_state):
        with Path(calls_path).open("a", encoding="utf-8") as stream:
            stream.write("node\n")
        return {"done": True}

    saver = build_graph_checkpointer(
        _APP_DSN, tenant_id=DB_TENANT_A, require_durable=True, run_setup=False
    )
    try:
        graph = (
            StateGraph(_State)
            .add_node("work", work)
            .add_edge(START, "work")
            .add_edge("work", END)
            .compile(checkpointer=saver)
        )
        driver = AgentGraphDriver(
            graph=graph, context_for=lambda *_: None, initial_input=lambda *_: {"run_id": run_id}
        )
        report = run_tick(
            queue=CrashQueue(
                lambda: CrashConnection.connect(_APP_DSN),
                lease_seconds=30,
                outer_retry_policy=replace(DEFAULT_OUTER_RETRY_POLICY, backoff_ms=1000),
            ),
            run_store=PostgresRunStateStore(factory),
            outbox=OutboxService(factory),
            driver=driver,
            dispatcher=lambda _: "synthetic:unused",
            scope=scope,
            worker_id="settlement-" + phase,
            limit=1,
        )
        print(json.dumps(asdict(report)))
    finally:
        saver.conn.close()


@pytest.mark.parametrize("phase,exit_code", [("before_audit", 41), ("after_commit", 42)])
def test_hard_death_at_settlement_recovers_without_completed_node_replay(
    seed_tenants,
    pg_admin,
    app_conn_factory,
    scope_a,
    tmp_path,
    record_property,
    phase,
    exit_code,
):
    setup = build_graph_checkpointer(_ADMIN_DSN, require_durable=True, run_setup=True)
    setup.conn.close()
    run_id = _create(app_conn_factory, scope_a)
    calls_path = tmp_path / "settlement-node-calls.txt"

    def worker(mode):
        return subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                "-c",
                "import sys; from test.integration.test_runtime_settlement_recovery_pg "
                "import _crash_worker; _crash_worker(*sys.argv[1:])",
                run_id,
                mode,
                str(calls_path),
            ],
            cwd=_ROOT,
            env=os.environ.copy(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
            check=False,
        )

    started = time.monotonic()
    child = worker(phase)
    assert child.returncode == exit_code, child.stderr
    crashed = _row(pg_admin, run_id)
    queue = PostgresRunQueue(app_conn_factory)
    assert queue.claim_due("too-early", scope_a) == ()
    if phase == "before_audit":
        assert crashed["status"] == "created"
        assert PostgresRunStateStore(app_conn_factory).checkpoints(run_id, scope_a) == []
        # Real database clock and actual 30-second lease. No timestamp rewriting.
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            row = pg_admin.execute(
                "SELECT lease_expires_at<=clock_timestamp() AS expired FROM graph_runs "
                "WHERE run_id=%s",
                (run_id,),
            ).fetchone()
            if row["expired"]:
                break
            time.sleep(0.25)
        else:
            pytest.fail("real lease did not expire within the local test deadline")
        # The real expiry sweep charges the abandoned attempt and enforces backoff.
        assert queue.claim_due("expiry-sweep", scope_a) == ()
        charged = _row(pg_admin, run_id)
        assert charged["outer_failure_count"] == 1
        assert (charged["retry_not_before"] - charged["last_failure_at"]).total_seconds() > 0
        time.sleep(1.05)
    else:
        assert crashed["status"] == "completed"
    recovered = worker("replacement")
    assert recovered.returncode == 0, recovered.stderr
    assert _row(pg_admin, run_id)["status"] == "completed"
    assert calls_path.read_text(encoding="utf-8").splitlines() == ["node"]
    assert (
        PostgresRunStateStore(app_conn_factory)
        .checkpoints(run_id, scope_a)
        .count("agent.completed")
        == 1
    )
    assert queue.claim_due("duplicate", scope_a) == ()
    record_property(
        "runtime_evidence",
        json.dumps(
            {
                "scenario": phase,
                "process_exit": child.returncode,
                "node_calls": 1,
                "elapsed_seconds": time.monotonic() - started,
                "lease_seconds": 30,
                "clock_rewritten": False,
                "final_row": _row(pg_admin, run_id),
            },
            default=str,
        ),
    )
