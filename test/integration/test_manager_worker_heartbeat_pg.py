"""PLAN68 D68-17: the manager tick leaves a liveness row that the intake screen can trust.

Configuration is not liveness. These tests drive the real tick and the maintenance role, and
check that only a clean tick moves the last success time while every tick measures backlog.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from src.domain.services.manager_worker_liveness import is_worker_delayed
from src.infrastructure.persistence.manager_worker_heartbeat import (
    manager_worker_last_success,
    record_manager_worker_heartbeat,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_message_processing_pg import env as env
from test.integration.test_manager_message_tick_e2e_pg import start_worker as start_worker
from test.integration.test_manager_recheck_tick_e2e_pg import (
    monitoring_case,
    rows,
    wait_until_due,
)
from test.integration.test_manager_recheck_tick_e2e_pg import recheck_worker as recheck_worker

pytestmark = pytest.mark.integration


@pytest.fixture
def maintenance(admin_conn_factory):
    @contextmanager
    def connect():
        with admin_conn_factory() as conn, conn.transaction():
            conn.execute("SET LOCAL ROLE manager_message_maintenance")
            yield conn

    return connect


def test_a_clean_tick_records_success_and_the_screen_reads_only_that_time(env, recheck_worker):
    runner, _, _ = recheck_worker()
    assert manager_worker_last_success(env["app"]) is None, "no tick has run yet"

    report = runner()

    beat = report["manager_heartbeat"]
    assert beat is not None and beat["success"] is True, report
    last = manager_worker_last_success(env["app"])
    assert last is not None
    assert not is_worker_delayed(last, now=datetime.now(UTC), stale_after=timedelta(minutes=5))
    [row] = rows(env, "agent_manager_worker_heartbeats", "worker=%s", "manager_tick")
    assert row["last_success_at"] == last and row["last_attempt_at"] >= last


def test_a_failed_tick_records_its_attempt_but_keeps_the_last_success(env, maintenance):
    first = record_manager_worker_heartbeat(maintenance, success=True)
    second = record_manager_worker_heartbeat(maintenance, success=False)
    assert second.last_success_at == first.last_success_at
    assert second.last_attempt_at > first.last_attempt_at


def test_the_backlog_counts_a_due_recheck_that_no_worker_has_taken(
    env, recheck_worker, monkeypatch, maintenance
):
    runner, _, _ = recheck_worker()
    work = monitoring_case(env, runner, monkeypatch)
    wait_until_due(work["due"])

    beat = record_manager_worker_heartbeat(maintenance, success=True)

    assert beat.oldest_due_wait_seconds is not None and beat.oldest_due_wait_seconds >= 0
    runner()
    after = record_manager_worker_heartbeat(maintenance, success=True)
    assert after.oldest_due_wait_seconds is None, "the recheck was consumed"


@pytest.mark.security
def test_only_the_functions_touch_the_heartbeat_row(env, app_conn_factory, maintenance):
    record_manager_worker_heartbeat(maintenance, success=True)
    tenant = env["access"].tenant_id
    for statement in (
        "SELECT * FROM agent_manager_worker_heartbeats",
        "UPDATE agent_manager_worker_heartbeats SET in_flight_leases=0",
        "SELECT * FROM app.record_manager_worker_heartbeat(true)",
    ):
        with app_conn_factory() as conn, conn.transaction():
            GucTenantScope(tenant).apply(conn)
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(statement)
