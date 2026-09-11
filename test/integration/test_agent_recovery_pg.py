"""PLAN_66 RUN-01: real queue and tenant-bound saver survive worker replacement.

The subprocess uses production queue/state/checkpointer/driver code. Two tiny
graph nodes and a local append-only call log replace the model and external
effects so completed-node replay is observable across process boundaries.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from threading import Event
from typing import Any, TypedDict
from uuid import uuid4

import psycopg
import pytest
from langgraph.checkpoint.base import empty_checkpoint
from langgraph.graph import END, START, StateGraph
from src.infrastructure.agents.tick_driver import AgentGraphDriver
from src.infrastructure.kernel.run_queue import PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.outbox.worker import OutboxService
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.policy.static_policy_provider import StaticPolicyProvider
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer
from src.infrastructure.runtime.tick import run_tick

from test.builders import make_identity
from test.conftest import DB_TENANT_A

pytestmark = pytest.mark.integration

_ADMIN_DSN = os.environ.get(
    "STOREOS_TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5433/storeos"
)
_APP_DSN = os.environ.get("STOREOS_TEST_APP_DSN", "postgresql://app:app@127.0.0.1:5433/storeos")
_ROOT = Path(__file__).resolve().parents[2]


class _RecoveryState(TypedDict, total=False):
    seed: str
    prepared: bool
    finished: bool
    finalized: bool


def _worker(run_id: str, mode: str, log_path: str) -> None:
    """Run exactly one queue pass in a fresh interpreter; never run setup DDL."""
    scope = GucTenantScope(DB_TENANT_A)

    def app_connection() -> Any:
        return psycopg.connect(_APP_DSN)

    def record(value: str) -> None:
        with Path(log_path).open("a", encoding="utf-8") as stream:
            stream.write(value + "\n")

    def prepare(_state: _RecoveryState) -> dict[str, bool]:
        record("prepare")
        return {"prepared": True}

    def work(state: _RecoveryState) -> dict[str, bool]:
        assert state["prepared"] and state["seed"] == "initial"
        record("work")
        if mode == "transient":
            raise TimeoutError("synthetic private provider response")
        if mode == "crash":
            # A hard exit bypasses finally blocks, queue release and saver.close.
            os._exit(31)
        return {"finished": True}

    def initial_input(_claimed: Any, _scope: Any) -> dict[str, str]:
        record("seed")
        return {"seed": "initial"}

    def finalize(_state: _RecoveryState) -> dict[str, bool]:
        record("finalize")
        return {"finalized": True}

    saver = build_graph_checkpointer(
        _APP_DSN, tenant_id=DB_TENANT_A, require_durable=True, run_setup=False
    )
    if mode in {"crash_after_write", "crash_after_retry_write", "crash_after_start_write"}:
        prepare_writes_saved = Event()
        original_put_writes, original_put = saver.put_writes, saver.put
        target_channel = {
            "crash_after_write": "prepared",
            "crash_after_retry_write": "finished",
            "crash_after_start_write": "seed",
        }[mode]

        def put_writes(config: Any, writes: Any, task_id: str, task_path: str = "") -> None:
            original_put_writes(config, writes, task_id, task_path)
            if any(channel == target_channel for channel, _value in writes):
                prepare_writes_saved.set()

        def put(config: Any, checkpoint: Any, metadata: Any, versions: Any) -> Any:
            if checkpoint["channel_values"].get(target_channel):
                assert prepare_writes_saved.wait(10), "prepare writes were not persisted"
                os._exit(32)
            return original_put(config, checkpoint, metadata, versions)

        # Injection preserves the real PG writes and prevents only the successor
        # checkpoint, modeling hard death between two durable framework writes.
        saver.put_writes, saver.put = put_writes, put
    try:
        builder = StateGraph(_RecoveryState)
        builder.add_node("prepare", prepare)
        builder.add_node("work", work)
        builder.add_node("finalize", finalize)
        builder.add_edge(START, "prepare")
        builder.add_edge("prepare", "work")
        builder.add_edge("work", "finalize")
        builder.add_edge("finalize", END)
        graph = builder.compile(
            checkpointer=saver, interrupt_after=["prepare"] if mode == "pause" else None
        )
        driver = AgentGraphDriver(
            graph=graph, context_for=lambda _c, _s: None, initial_input=initial_input
        )
        report = run_tick(
            queue=PostgresRunQueue(app_connection),
            run_store=PostgresRunStateStore(app_connection),
            outbox=OutboxService(app_connection),
            driver=driver,
            dispatcher=lambda _ref: "unused",
            scope=scope,
            worker_id=f"recovery-{mode}",
            limit=1,
        )
        print(json.dumps(asdict(report)))
    finally:
        saver.conn.close()


def _invoke_worker(run_id: str, mode: str, log_path: Path) -> subprocess.CompletedProcess[str]:
    program = (
        "import sys\n"
        "from test.integration.test_agent_recovery_pg import _worker\n"
        "_worker(*sys.argv[1:])\n"
    )
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-c", program, run_id, mode, str(log_path)],
        cwd=_ROOT,
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=45,
        check=False,
    )


@pytest.mark.parametrize(
    "mode,first_exit",
    [
        ("transient", 0),
        ("crash", 31),
        ("pause", 0),
        ("crash_after_write", 32),
        ("crash_after_start_write", 32),
    ],
)
def test_next_worker_resumes_saved_node_without_replaying_completed_work(
    seed_tenants: Any,
    app_conn_factory: Any,
    pg_admin: Any,
    scope_a: Any,
    tmp_path: Path,
    mode: str,
    first_exit: int,
) -> None:
    setup = build_graph_checkpointer(_ADMIN_DSN, require_durable=True, run_setup=True)
    setup.conn.close()
    run_id = str(uuid4())
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        run_id=run_id,
        model_name="deepseek-chat",
        policy_version="static-v1",
        tool_registry_version="static-v1",
        model_policy_version="static-v1",
    )
    run_store = PostgresRunStateStore(app_conn_factory)
    run_store.create(
        identity, StaticPolicyProvider().snapshot_for(identity), scope_a, capability="mon03"
    )
    call_log = tmp_path / "node-calls.txt"
    first = _invoke_worker(run_id, mode, call_log)
    assert first.returncode == first_exit, first.stderr
    assert "synthetic private provider response" not in first.stderr
    row = pg_admin.execute(
        "SELECT status, lease_owner FROM graph_runs WHERE run_id=%s", (run_id,)
    ).fetchone()
    # Claim/release only change the lease; this minimal driver leaves CREATED
    # claimable until the queue receives an explicit terminal/approval outcome.
    assert row["status"] == "created"
    if mode in {"crash", "crash_after_write", "crash_after_start_write"}:
        assert row["lease_owner"] == f"recovery-{mode}"
        assert PostgresRunQueue(app_conn_factory).claim_due("too-early", scope_a) == ()
        # Advance the persisted lease deadline instead of waiting for real time.
        pg_admin.execute(
            "UPDATE graph_runs SET lease_expires_at=now()-interval '1 second' WHERE run_id=%s",
            (run_id,),
        )
        _recover_expired_run(pg_admin, app_conn_factory, scope_a, run_id, expected_count=1)
    else:
        assert row["lease_owner"] is None
    if mode == "transient":
        report = json.loads(first.stdout)
        assert report["retry_scheduled"] == [run_id]
        assert report["completed"] == []
        assert PostgresRunQueue(app_conn_factory).claim_due("before-backoff", scope_a) == ()
        _make_retry_due(pg_admin, run_id)

    resumed = _invoke_worker(run_id, "resume", call_log)
    assert resumed.returncode == 0, resumed.stderr
    final = pg_admin.execute(
        "SELECT status, termination_reason, lease_owner FROM graph_runs WHERE run_id=%s",
        (run_id,),
    ).fetchone()
    assert (final["status"], final["termination_reason"], final["lease_owner"]) == (
        "completed",
        "completed",
        None,
    )
    calls = call_log.read_text(encoding="utf-8").splitlines()
    assert calls.count("seed") == calls.count("prepare") == 1
    assert calls.count("work") == (
        1 if mode in {"pause", "crash_after_write", "crash_after_start_write"} else 2
    )
    assert calls.count("finalize") == 1
    duplicate = _invoke_worker(run_id, "resume", call_log)
    assert duplicate.returncode == 0, duplicate.stderr
    assert call_log.read_text(encoding="utf-8").splitlines() == calls


def _make_retry_due(pg_admin: Any, run_id: str, *, expected_count: int = 1) -> None:
    """Advance a verified persisted retry deadline; never erase the failure count."""
    row = pg_admin.execute(
        "SELECT outer_failure_count, retry_not_before > now() AS delayed "
        "FROM graph_runs WHERE run_id=%s",
        (run_id,),
    ).fetchone()
    assert row["outer_failure_count"] == expected_count and row["delayed"] is True
    pg_admin.execute(
        "UPDATE graph_runs SET retry_not_before=now()-interval '1 second' WHERE run_id=%s",
        (run_id,),
    )


def _recover_expired_run(
    pg_admin: Any,
    app_conn_factory: Any,
    scope: Any,
    run_id: str,
    *,
    expected_count: int,
) -> None:
    """Run the real expiry scan, then advance only its durable backoff deadline."""
    assert PostgresRunQueue(app_conn_factory).claim_due("expiry-recovery", scope) == ()
    _make_retry_due(pg_admin, run_id, expected_count=expected_count)


def test_legacy_incomplete_input_checkpoint_is_not_reported_completed(
    seed_tenants: Any, app_conn_factory: Any, pg_admin: Any, scope_a: Any, tmp_path: Path
) -> None:
    """Reproduce the partial input-only checkpoint observed after an async hard exit.

    Its input channel version exists but the channel value/pending work is absent.
    The original input cannot be reconstructed safely, so no automatic reseed or
    successful terminal transition is permitted.
    """
    setup = build_graph_checkpointer(_ADMIN_DSN, require_durable=True, run_setup=True)
    setup.conn.close()
    run_id = str(uuid4())
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        run_id=run_id,
        model_name="deepseek-chat",
        policy_version="static-v1",
        tool_registry_version="static-v1",
        model_policy_version="static-v1",
    )
    PostgresRunStateStore(app_conn_factory).create(
        identity, StaticPolicyProvider().snapshot_for(identity), scope_a, capability="mon03"
    )
    saver = build_graph_checkpointer(
        _APP_DSN, tenant_id=DB_TENANT_A, require_durable=True, run_setup=False
    )
    try:
        checkpoint = empty_checkpoint()
        checkpoint["channel_versions"] = {"__start__": "1"}
        saver.put(
            {"configurable": {"thread_id": f"{DB_TENANT_A}:{run_id}", "checkpoint_ns": ""}},
            checkpoint,
            {"source": "input", "step": -1, "parents": {}},
            {"__start__": "1"},
        )
    finally:
        saver.conn.close()
    call_log = tmp_path / "incomplete-node-calls.txt"
    result = _invoke_worker(run_id, "resume", call_log)
    assert result.returncode == 0, result.stderr
    assert not call_log.exists()
    final = pg_admin.execute(
        "SELECT status, termination_reason, lease_owner FROM graph_runs WHERE run_id=%s",
        (run_id,),
    ).fetchone()
    assert final["status"] == "failed"
    assert final["termination_reason"] == "failed"
    assert final["lease_owner"] is None

    # The permanently damaged oldest run must not starve a valid following run.
    following_id = str(uuid4())
    following = make_identity(
        tenant_id=DB_TENANT_A,
        run_id=following_id,
        model_name="deepseek-chat",
        policy_version="static-v1",
        tool_registry_version="static-v1",
        model_policy_version="static-v1",
    )
    PostgresRunStateStore(app_conn_factory).create(
        following, StaticPolicyProvider().snapshot_for(following), scope_a, capability="mon03"
    )
    following_result = _invoke_worker(following_id, "resume", tmp_path / "following.txt")
    assert following_result.returncode == 0, following_result.stderr
    assert (
        pg_admin.execute(
            "SELECT status FROM graph_runs WHERE run_id=%s", (following_id,)
        ).fetchone()["status"]
        == "completed"
    )


def test_successful_retry_writes_with_old_error_marker_resume_the_successor(
    seed_tenants: Any, app_conn_factory: Any, pg_admin: Any, scope_a: Any, tmp_path: Path
) -> None:
    setup = build_graph_checkpointer(_ADMIN_DSN, require_durable=True, run_setup=True)
    setup.conn.close()
    run_id = str(uuid4())
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        run_id=run_id,
        model_name="deepseek-chat",
        policy_version="static-v1",
        tool_registry_version="static-v1",
        model_policy_version="static-v1",
    )
    PostgresRunStateStore(app_conn_factory).create(
        identity, StaticPolicyProvider().snapshot_for(identity), scope_a, capability="mon03"
    )
    call_log = tmp_path / "retry-node-calls.txt"
    first = _invoke_worker(run_id, "transient", call_log)
    assert first.returncode == 0, first.stderr
    assert json.loads(first.stdout)["retry_scheduled"] == [run_id]
    _make_retry_due(pg_admin, run_id)
    retried = _invoke_worker(run_id, "crash_after_retry_write", call_log)
    assert retried.returncode == 32, retried.stderr
    assert call_log.read_text(encoding="utf-8").splitlines() == ["seed", "prepare", "work", "work"]
    assert PostgresRunQueue(app_conn_factory).claim_due("too-early", scope_a) == ()
    pg_admin.execute(
        "UPDATE graph_runs SET lease_expires_at=now()-interval '1 second' WHERE run_id=%s",
        (run_id,),
    )
    _recover_expired_run(pg_admin, app_conn_factory, scope_a, run_id, expected_count=2)
    settled = _invoke_worker(run_id, "resume", call_log)
    assert settled.returncode == 0, settled.stderr
    assert call_log.read_text(encoding="utf-8").splitlines() == [
        "seed",
        "prepare",
        "work",
        "work",
        "finalize",
    ]
    assert (
        pg_admin.execute(
            "SELECT status FROM graph_runs WHERE run_id=%s",
            (run_id,),
        ).fetchone()["status"]
        == "completed"
    )
