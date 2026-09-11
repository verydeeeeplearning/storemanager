"""Measured RUN-03 workload; local cadence/policy are not the D66-10 SLO."""

from __future__ import annotations

import json
import time
from collections import Counter
from dataclasses import replace
from uuid import uuid4

import pytest
from langgraph.graph import END, START, StateGraph
from src.infrastructure import composition
from src.infrastructure.agents.tick_driver import AgentGraphDriver
from src.infrastructure.kernel.run_queue import DEFAULT_OUTER_RETRY_POLICY, PostgresRunQueue
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer

from test.conftest import _ADMIN_DSN, _APP_DSN, DB_STORE_B, DB_TENANT_A, DB_TENANT_B
from test.integration.test_runtime_settlement_recovery_pg import _create, _row, _State

pytestmark = pytest.mark.integration


def test_repeated_failure_preserves_real_store_and_tenant_processing_opportunities(
    seed_tenants,
    pg_admin,
    app_conn_factory,
    admin_conn_factory,
    scope_a,
    monkeypatch,
    record_property,
):
    for name in (
        "DEEPSEEK_TIMEOUT_S",
        "DEEPSEEK_MAX_RETRIES",
        "INNER_AGENT_MAX_TURNS",
        "OUTER_RUN_LEASE_SECONDS",
        "OUTER_RUN_LEASE_HEARTBEAT_SECONDS",
        "TICK_LIVE_RUNS_PER_REQUEST",
        "TICK_REQUEST_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("APP_ENV", "test")
    setup = build_graph_checkpointer(_ADMIN_DSN, require_durable=True, run_setup=True)
    setup.conn.close()
    second_store = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'runtime healthy store')",
        (second_store, DB_TENANT_A),
    )
    runs = {
        "poison": _create(app_conn_factory, scope_a),
        "same_tenant": _create(app_conn_factory, scope_a, store_id=second_store),
        "other_tenant": _create(app_conn_factory, GucTenantScope(DB_TENANT_B), store_id=DB_STORE_B),
    }
    # Keep production scheduler defaults, RLS, queue, quota and checkpointer.
    # Freeze a supported 1-second base retry policy for this bounded local workload.
    policy = replace(DEFAULT_OUTER_RETRY_POLICY, backoff_ms=1000)
    freeze = PostgresRunQueue(app_conn_factory, outer_retry_policy=policy)
    [claim] = freeze.claim_due("freeze-local-policy", scope_a, limit=1)
    assert claim.run_id == runs["poison"]
    assert freeze.release(
        claim.run_id, scope_a, worker_id=claim.lease_owner, run_version=claim.run_version
    )
    started = time.monotonic()
    node_calls, attempts, reports, retries = [], [], [], []
    completed_at = {}
    savers = {}

    def work(state):
        node_calls.append({"run_id": state["run_id"], "seconds": time.monotonic() - started})
        if state["run_id"] == runs["poison"]:
            raise TimeoutError("synthetic poisoned store")
        return {"done": True}

    def driver(run, scope):
        attempts.append(
            {
                "run_id": run.run_id,
                "version": run.run_version,
                "seconds": time.monotonic() - started,
            }
        )
        if scope.tenant_id not in savers:
            savers[scope.tenant_id] = build_graph_checkpointer(
                _APP_DSN, tenant_id=scope.tenant_id, require_durable=True, run_setup=False
            )
        graph = (
            StateGraph(_State)
            .add_node("work", work)
            .add_edge(START, "work")
            .add_edge("work", END)
            .compile(checkpointer=savers[scope.tenant_id])
        )
        return AgentGraphDriver(
            graph=graph,
            context_for=lambda *_: None,
            initial_input=lambda *_: {"run_id": run.run_id},
        )(run, scope)

    runner = composition.build_tick_runtime(
        app_factory=app_conn_factory,
        admin_factory=admin_conn_factory,
        driver=driver,
        dispatcher=lambda _: pytest.fail("workload has no external job"),
    )
    assert runner is not None
    try:
        while time.monotonic() - started < 35:
            report = runner()
            reports.append(
                {
                    "seconds": time.monotonic() - started,
                    "claimed": report["outer_claimed"],
                    "driven": report["outer_driven"],
                    "completed": report["completed"],
                    "retry": report["outer_retry_scheduled"],
                }
            )
            assert report["live_runs_per_request"] == 1
            assert len(report["outer_driven"]) <= 1
            assert len(report["outer_claimed"]) <= 1
            assert report["outer_failure_recording_errors"] == report["outer_lease_lost"] == []
            assert report["outer_deadline_exhausted"] is False
            for run_id in report["completed"]:
                completed_at.setdefault(run_id, time.monotonic() - started)
            if report["outer_retry_scheduled"]:
                row = _row(pg_admin, runs["poison"])
                retries.append(
                    {
                        "count": row["outer_failure_count"],
                        "delay_seconds": (
                            row["retry_not_before"] - row["last_failure_at"]
                        ).total_seconds(),
                    }
                )
            if len(completed_at) == 3:
                break
            time.sleep(0.1)
        else:
            pytest.fail("local synthetic workload did not settle before the test watchdog")
        assert Counter(item["run_id"] for item in node_calls) == {
            runs["poison"]: 4,
            runs["same_tenant"]: 1,
            runs["other_tenant"]: 1,
        }
        assert len(attempts) == len({(item["run_id"], item["version"]) for item in attempts}) == 6
        assert retries == [
            {"count": 1, "delay_seconds": 1},
            {"count": 2, "delay_seconds": 2},
            {"count": 3, "delay_seconds": 4},
        ]
        assert _row(pg_admin, runs["poison"])["status"] == "timed_out"
        for label in ("same_tenant", "other_tenant"):
            assert _row(pg_admin, runs[label])["status"] == "completed"
            assert completed_at[runs[label]] < completed_at[runs["poison"]]
        for _ in range(2):
            assert runner()["outer_driven"] == []
        assert len(node_calls) == 6
        record_property(
            "runtime_evidence",
            json.dumps(
                {
                    "runs": runs,
                    "elapsed_seconds": time.monotonic() - started,
                    "tick_count": len(reports) + 2,
                    "attempts": attempts,
                    "node_calls": node_calls,
                    "completed_seconds": completed_at,
                    "retry_delays": retries,
                    "reports": reports,
                    "clock_rewritten": False,
                    "scheduler_global_limit": 1,
                    "poll_interval_seconds": 0.1,
                    "frozen_retry_base_ms": 1000,
                    "live_model_calls": 0,
                    "external_effects": 0,
                    "D66_10_SLO_confirmed": False,
                }
            ),
        )
    finally:
        for saver in savers.values():
            saver.conn.close()
