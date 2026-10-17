"""Authored only: graph-row lock wait cannot extend an operational input authority window."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Event
from time import monotonic, sleep

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.manager_agent_operational_output import (
    PostgresManagerAgentOperationalOutput,
)
from src.infrastructure.persistence.manager_operational_results import (
    PostgresManagerOperationalResults,
)

from test.integration.test_autonomous_manager_intents_pg import proposed_env as proposed_env
from test.integration.test_manager_agent_followups_pg import followup_env as followup_env
from test.integration.test_manager_agent_wakeup_pg import env as env
from test.integration.test_manager_agent_wakeup_pg import wakeups as wakeups

pytestmark = [pytest.mark.integration, pytest.mark.security]


def _db_now(admin):
    return admin.execute("SELECT clock_timestamp() AS at").fetchone()["at"]


def _wait_for_graph_lock(admin, pending, pid, blocker_pid, input_expires_at):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        assert not pending.done(), "the actual operation must block before input expiration"
        row = admin.execute(
            "SELECT wait_event_type,pg_blocking_pids(pid) AS blockers,query "
            "FROM pg_stat_activity WHERE pid=%s",
            (pid,),
        ).fetchone()
        assert _db_now(admin) < input_expires_at, "input expired before the intended row-lock wait"
        if row and row["wait_event_type"] == "Lock" and blocker_pid in row["blockers"]:
            assert "SELECT * FROM graph_runs" in row["query"]
            assert "FOR UPDATE" in row["query"]
            return
        sleep(0.02)
    pytest.fail("operation did not reach the actual graph_runs row lock")


@pytest.mark.parametrize("operation", ["prior_output", "publish_final_replay"])
def test_output_replay_expiring_during_actual_graph_row_lock_wait_is_denied(
    followup_env, operation
):
    value, context = followup_env, followup_env["context"]
    admin, connect = value["env"]["admin"], value["env"]["app"]
    access = value["env"]["access"]
    input_prepared_at = context.identity.authority_context["manager_input_prepared_at"]
    input_expires_at = context.identity.authority_context["manager_input_expires_at"]
    prepared_at = datetime.fromisoformat(input_prepared_at)
    expires_at = datetime.fromisoformat(input_expires_at)
    assert expires_at - prepared_at == timedelta(seconds=30)
    text, call_id = "현재 연결 자료를 확인한 비공개 결과입니다.", "lock-expiry-existing-output"
    output = PostgresManagerAgentOperationalOutput(connect, sources=value["sources"])
    result_ref = output.publish_final(context, text, call_id)
    assert output.prior_output(context) == result_ref
    before = admin.execute(
        "SELECT * FROM agent_manager_operational_outputs WHERE tenant_id=%s AND run_id=%s "
        "AND tool_call_id=%s",
        (context.identity.tenant_id, context.identity.run_id, call_id),
    ).fetchone()
    assert before and before["expires_at"] > expires_at + timedelta(minutes=1)
    assert expires_at - _db_now(admin) > timedelta(seconds=5)
    case = value["cases"].load(value["case_id"], value["scope"], store_id=context.identity.store_id)
    assert case is not None
    started, worker_pid = Event(), []

    def waiting_connection():
        conn = connect()
        # Bound cleanup even if a failed assertion leaves the worker in a query.
        conn.execute("SET statement_timeout='45000ms'")
        worker_pid.append(conn.info.backend_pid)
        started.set()
        return conn

    waiting_output = PostgresManagerAgentOperationalOutput(
        waiting_connection, sources=value["sources"]
    )

    def invoke():
        if operation == "prior_output":
            return waiting_output.prior_output(context)
        return waiting_output.publish_final(context, text, call_id)

    # Only a lock is taken. Immutable wakeup/source/output timestamps and the
    # current Case, identity, policy and lease are not rewritten by this test.
    with connect() as blocker, ThreadPoolExecutor(max_workers=1) as pool:
        value["scope"].apply(blocker)
        held = blocker.execute(
            "SELECT run_id FROM graph_runs WHERE tenant_id=%s AND run_id=%s FOR UPDATE",
            (context.identity.tenant_id, context.identity.run_id),
        ).fetchone()
        assert held and str(held[0]) == context.identity.run_id
        pending = pool.submit(invoke)
        try:
            assert started.wait(timeout=5)
            _wait_for_graph_lock(
                admin, pending, worker_pid[0], blocker.info.backend_pid, expires_at
            )
            remaining = max(0, (expires_at - _db_now(admin)).total_seconds())
            admin.execute("SELECT pg_sleep(%s)", (remaining + 0.1,))
            assert expires_at <= _db_now(admin) < before["expires_at"]
            assert not pending.done(), "the operation must still wait while input TTL passes"
        finally:
            blocker.rollback()
        with pytest.raises(PermissionDenied):
            pending.result(timeout=5)

    after = admin.execute(
        "SELECT * FROM agent_manager_operational_outputs WHERE tenant_id=%s AND run_id=%s "
        "AND tool_call_id=%s",
        (context.identity.tenant_id, context.identity.run_id, call_id),
    ).fetchone()
    assert after == before
    assert (
        admin.execute(
            "SELECT count(*) AS n FROM agent_manager_operational_outputs "
            "WHERE tenant_id=%s AND run_id=%s",
            (context.identity.tenant_id, context.identity.run_id),
        ).fetchone()["n"]
        == 1
    )
    current_run = admin.execute(
        "SELECT run_version,lease_owner,lease_expires_at,stop_requested_at FROM graph_runs "
        "WHERE tenant_id=%s AND run_id=%s",
        (context.identity.tenant_id, context.identity.run_id),
    ).fetchone()
    assert current_run["run_version"] == context.run_version
    assert current_run["lease_owner"] == context.lease_owner
    assert current_run["stop_requested_at"] is None
    assert current_run["lease_expires_at"] > _db_now(admin)
    retained = PostgresManagerOperationalResults(connect).read(
        ProductIdentity(access.tenant_id, access.actor_id, access.role, context.identity.store_id),
        case,
    )
    assert retained and retained.result_ref == result_ref and retained.body
