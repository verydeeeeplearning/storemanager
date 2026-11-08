"""Real PG coverage/canary for a server-committed terminal receipt; no model/provider."""

from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from psycopg.types.json import Jsonb
from src.domain.entities.phase2_foundations import CanaryPolicy
from src.infrastructure.observability.runtime_trace import (
    ACTIVE_TRACE_BASELINE,
    ACTIVE_TRACE_BASELINE_REF,
    PostgresTrajectoryStore,
)
from src.infrastructure.runtime.canary import (
    PostgresRuntimeCanaryAllocator,
    PostgresRuntimeCanaryMonitor,
)

from test.builders import make_identity, make_policy
from test.conftest import DB_TENANT_A, DB_TENANT_B
from test.integration.test_runtime_trajectory_eval_canary_pg import _envelope, _variant

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    ("case", "path", "complete", "errors"),
    [
        ("intentional", "case_terminal", True, 0),
        ("unproved", "tool_failure", False, 1),
        ("tool_marker_only", "tool_failure", False, 1),
        ("last_unproved", "tool_failure", False, 1),
        ("guarded", "tool_failure", True, 1),
        ("legacy", "unavailable", False, 1),
        ("missing_tool", "case_terminal", False, 1),
        ("failed_receipt", "tool_failure", False, 1),
    ],
)
def test_case_terminal_coverage_and_canary_keep_failure_and_frozen_baseline_boundaries(
    seed_tenants, run_store, scope_a, app_conn_factory, pg_admin, case, path, complete, errors
):
    run_id = str(uuid4())
    receipt = "manager-agent-case-question:" + str(uuid4())
    identity = make_identity(
        tenant_id=DB_TENANT_A,
        run_id=run_id,
        trace_id=f"trace:{run_id}",
        event_id=f"event:{run_id}",
        idempotency_key=f"run:{run_id}",
        store_id=seed_tenants["store_a"],
    )
    policy = make_policy(tenant_id=DB_TENANT_A)
    run_store.create(identity, policy, scope_a, capability="mon03")
    trajectory = PostgresTrajectoryStore(app_conn_factory)
    legacy = case == "legacy"
    baseline = {
        key: value
        for key, value in ACTIVE_TRACE_BASELINE.items()
        if not legacy or key != "case_terminal"
    }
    baseline_ref = "trace-baseline:runtime-v3" if legacy else ACTIVE_TRACE_BASELINE_REF
    trajectory.register_baseline(
        tenant_id=DB_TENANT_A,
        capability="mon03",
        baseline_ref=baseline_ref,
        revision=3 if legacy else 4,
        required_events_by_path=baseline,
    )
    names = list(ACTIVE_TRACE_BASELINE["case_terminal"])
    if case == "missing_tool":
        names.remove("tool.call")
    if case == "guarded":
        names.insert(-1, "guardrail.block")
    if case == "last_unproved":
        names.append("trace.persist")
    for seq, name in enumerate(names, 1):
        ref = None
        if name == "tool.call" and case == "tool_marker_only":
            ref = receipt
        if name == "trace.persist" and case not in {"unproved", "tool_marker_only"}:
            ref = None if case == "last_unproved" and seq == len(names) else receipt
        trajectory.append(
            _envelope(identity, policy, seq, name, payload_ref=ref),
            identity,
            policy,
            baseline_ref=baseline_ref,
        )
    status = "failed" if case == "failed_receipt" else "cancelled"
    if legacy:
        with pytest.raises(ValueError, match="frozen baseline"):
            trajectory.coverage_for_run(
                tenant_id=DB_TENANT_A,
                run_id=run_id,
                terminal_status=status,
            )
    else:
        coverage = trajectory.coverage_for_run(
            tenant_id=DB_TENANT_A,
            run_id=run_id,
            terminal_status=status,
        )
        assert coverage.terminal_path == path and coverage.complete is complete
    with pytest.raises(ValueError, match="tenant scope"):
        trajectory.coverage_for_run(
            tenant_id=DB_TENANT_B,
            run_id=run_id,
            terminal_status=status,
        )
    allocator = PostgresRuntimeCanaryAllocator(app_conn_factory)
    assignment = allocator.freeze(
        identity,
        capability="mon03",
        baseline=_variant("known-good:v1", graph="g0"),
        candidate=_variant("case-terminal:v4"),
        rollout_percent=100,
        salt_version="canary-salt:v1",
    )
    assert assignment.assignment == "candidate"
    variant = _variant("case-terminal:v4")
    pg_admin.execute(
        "INSERT INTO model_versions("
        "id,tenant_id,capability,version,model_name,status,traffic_percent,version_bundle) "
        "VALUES(%s,%s,'mon03','case-terminal:v4','claude','canary',100,%s)",
        (
            str(uuid4()),
            DB_TENANT_A,
            Jsonb(
                {
                    key: value
                    for key, value in asdict(variant).items()
                    if key not in {"variant_ref", "model_name"}
                }
            ),
        ),
    )
    pg_admin.execute(
        "UPDATE graph_runs SET status=%s WHERE tenant_id=%s AND run_id=%s",
        (status, DB_TENANT_A, run_id),
    )
    now = datetime.now(UTC)
    evidence = PostgresRuntimeCanaryMonitor(app_conn_factory).collect(
        tenant_id=DB_TENANT_A,
        capability="mon03",
        candidate_version="case-terminal:v4",
        window_started_at=now - timedelta(hours=1),
        window_ended_at=now + timedelta(hours=1),
        policy=CanaryPolicy(1, 0.9, 0.05, 5000, 25),
    )
    assert evidence.metrics.samples == 1
    assert evidence.metrics.successes == 0
    assert evidence.metrics.errors == errors
    assert evidence.metrics.average_cost_krw == 0
