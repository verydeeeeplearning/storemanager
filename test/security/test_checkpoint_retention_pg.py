"""Terminal-only LangGraph checkpoint retention under real PostgreSQL RLS."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime

import pytest
from src.domain.value_objects.run_state import RunStatus
from src.infrastructure.runtime.checkpoint_retention import PostgresCheckpointSweeper
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer
from src.infrastructure.runtime.graph_driver import GraphRunDriver, build_ooda_graph

from test.builders import make_identity, make_policy

pytestmark = [pytest.mark.security, pytest.mark.integration]

_APP_DSN = os.environ.get(
    "STOREOS_TEST_APP_DSN", "postgresql://app:app@localhost:5433/storeos"
)


def _running_state(run_store, scope, run_id: str):  # noqa: ANN001, ANN202
    state = run_store.create(
        make_identity(tenant_id=scope.tenant_id, run_id=run_id),
        make_policy(tenant_id=scope.tenant_id),
        scope,
    )
    for target in (
        RunStatus.CONTEXT_LOADING,
        RunStatus.PLANNING,
        RunStatus.RUNNING,
    ):
        state = run_store.compare_and_set(state, target.value, scope)
    return state


def test_sweeper_deletes_only_expired_terminal_thread(
    seed_tenants,
    run_store,
    scope_a,
    app_conn_factory,
    pg_admin,
) -> None:
    del seed_tenants
    run_ids = {name: str(uuid.uuid4()) for name in ("terminal", "running", "waiting", "resuming")}

    terminal = _running_state(run_store, scope_a, run_ids["terminal"])
    run_store.compare_and_set(terminal, RunStatus.COMPLETED.value, scope_a)
    _running_state(run_store, scope_a, run_ids["running"])
    waiting = _running_state(run_store, scope_a, run_ids["waiting"])
    run_store.compare_and_set(waiting, RunStatus.WAITING_APPROVAL.value, scope_a)
    resuming = _running_state(run_store, scope_a, run_ids["resuming"])
    resuming = run_store.compare_and_set(
        resuming, RunStatus.WAITING_APPROVAL.value, scope_a
    )
    run_store.compare_and_set(resuming, RunStatus.RESUMING.value, scope_a)

    admin_saver = build_graph_checkpointer(
        os.environ.get(
            "STOREOS_TEST_ADMIN_DSN",
            "postgresql://postgres:postgres@localhost:5433/storeos",
        ),
        require_durable=True,
        run_setup=True,
    )
    admin_saver.conn.close()

    saver = build_graph_checkpointer(
        _APP_DSN,
        tenant_id=scope_a.tenant_id,
        require_durable=True,
    )
    try:
        driver = GraphRunDriver(build_ooda_graph(checkpointer=saver))
        for run_id in run_ids.values():
            assert driver.drive(run_id, tenant_id=scope_a.tenant_id).done is True
    finally:
        saver.conn.close()

    pg_admin.execute(
        "UPDATE graph_runs SET updated_at = now() - interval '31 days' "
        "WHERE run_id = ANY(%s)",
        (list(run_ids.values()),),
    )

    sweeper = PostgresCheckpointSweeper(
        app_conn_factory,
        lambda tenant_id: build_graph_checkpointer(
            _APP_DSN,
            tenant_id=tenant_id,
            require_durable=True,
        ),
        retention_days=30,
    )
    report = sweeper.sweep(scope_a.tenant_id, now=datetime.now(UTC))

    assert report.deleted_threads == 1
    counts = {
        name: pg_admin.execute(
            "SELECT count(*) AS count FROM checkpoints WHERE thread_id=%s",
            (f"{scope_a.tenant_id}:{run_id}",),
        ).fetchone()["count"]
        for name, run_id in run_ids.items()
    }
    assert counts["terminal"] == 0
    assert counts["running"] > 0
    assert counts["waiting"] > 0
    assert counts["resuming"] > 0
