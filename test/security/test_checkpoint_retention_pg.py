"""Terminal-only LangGraph checkpoint retention under real PostgreSQL RLS.

PLAN_44 Phase 3: 종전에는 `build_ooda_graph`+`GraphRunDriver`로 체크포인트를 만들었으나,
그래프는 **write를 유발하는 수단**일 뿐이고 여기서 지키는 불변식은 *terminal run의 만료
체크포인트만 삭제된다*는 것이다. 존치 컴포넌트(checkpointer·sweeper)의 공개 API에만 의존하도록
재작성한다.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime

import pytest
from langgraph.checkpoint.base import empty_checkpoint
from src.domain.value_objects.run_state import RunStatus
from src.infrastructure.runtime.checkpoint_retention import PostgresCheckpointSweeper
from src.infrastructure.runtime.checkpointer import build_graph_checkpointer

from test.builders import make_identity, make_policy

pytestmark = [pytest.mark.security, pytest.mark.integration]

_APP_DSN = os.environ.get("STOREOS_TEST_APP_DSN", "postgresql://app:app@127.0.0.1:5433/storeos")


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
    resuming = run_store.compare_and_set(resuming, RunStatus.WAITING_APPROVAL.value, scope_a)
    run_store.compare_and_set(resuming, RunStatus.RESUMING.value, scope_a)

    admin_saver = build_graph_checkpointer(
        os.environ.get(
            "STOREOS_TEST_ADMIN_DSN",
            "postgresql://postgres:postgres@127.0.0.1:5433/storeos",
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
        for run_id in run_ids.values():
            saver.put(
                {
                    "configurable": {
                        "thread_id": f"{scope_a.tenant_id}:{run_id}",
                        "checkpoint_ns": "",
                    }
                },
                empty_checkpoint(),
                {"source": "update", "step": 0, "parents": {}},
                {},
            )
    finally:
        saver.conn.close()

    pg_admin.execute(
        "UPDATE graph_runs SET updated_at = now() - interval '31 days' WHERE run_id = ANY(%s)",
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
