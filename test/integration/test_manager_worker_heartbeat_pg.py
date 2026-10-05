"""PLAN68 D68-17: the manager tick leaves a liveness row that the intake screen can trust.

Configuration is not liveness. These tests drive the real tick and the maintenance role, and
check that only a clean tick moves the last success time while every tick measures backlog.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta

import psycopg
import pytest
from src.domain.services.manager_worker_liveness import is_worker_delayed
from src.infrastructure.composition import parts
from src.infrastructure.persistence.manager_worker_heartbeat import (
    manager_worker_last_success,
    manager_worker_liveness_snapshot,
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
    snapshot = manager_worker_liveness_snapshot(env["app"])
    assert snapshot.last_success_at == last
    assert not is_worker_delayed(last, now=snapshot.observed_at, stale_after=timedelta(minutes=5))
    [row] = rows(env, "agent_manager_worker_heartbeats", "worker=%s", "manager_tick")
    assert row["last_success_at"] == last and row["last_attempt_at"] >= last


def test_a_failed_tick_records_its_attempt_but_keeps_the_last_success(env, maintenance):
    first = record_manager_worker_heartbeat(maintenance, success=True)
    second = record_manager_worker_heartbeat(maintenance, success=False)
    assert second.last_success_at == first.last_success_at
    assert second.last_attempt_at > first.last_attempt_at


def test_an_app_read_without_a_tick_still_observes_the_database_clock(env):
    before = env["admin"].execute("SELECT clock_timestamp() AS now").fetchone()["now"]
    snapshot = manager_worker_liveness_snapshot(env["app"])
    after = env["admin"].execute("SELECT clock_timestamp() AS now").fetchone()["now"]
    assert snapshot.last_success_at is None
    assert before <= snapshot.observed_at <= after
    assert is_worker_delayed(
        snapshot.last_success_at, now=snapshot.observed_at, stale_after=timedelta(minutes=5)
    )


def test_an_app_snapshot_pairs_the_recorded_success_with_its_database_observation(env, maintenance):
    beat = record_manager_worker_heartbeat(maintenance, success=True)
    snapshot = manager_worker_liveness_snapshot(env["app"])
    assert snapshot.last_success_at == beat.last_success_at
    assert snapshot.observed_at >= snapshot.last_success_at
    assert manager_worker_last_success(env["app"]) == snapshot.last_success_at
    assert not is_worker_delayed(
        snapshot.last_success_at, now=snapshot.observed_at, stale_after=timedelta(minutes=5)
    )


@pytest.mark.parametrize("host_skew", [timedelta(minutes=-15), timedelta(minutes=15)])
@pytest.mark.parametrize("success_offset,expected", [(-360, True), (-60, False), (60, True)])
def test_the_real_app_reader_keeps_stale_and_reversed_heartbeat_delayed_despite_host_clock(
    env, maintenance, monkeypatch, host_skew, success_offset, expected
):
    record_manager_worker_heartbeat(maintenance, success=True)
    # Administrative fixture data represents elapsed time or a DB clock reversal.
    # No DB/host clock, production recorder, role or function grant is changed.
    env["admin"].execute(
        "WITH observed AS (SELECT clock_timestamp() AS now) "
        "UPDATE agent_manager_worker_heartbeats "
        "SET last_success_at=observed.now+make_interval(secs => %s),"
        "last_attempt_at=observed.now+make_interval(secs => %s) FROM observed "
        "WHERE worker='manager_tick'",
        (success_offset, max(success_offset, 0)),
    )
    database_now = env["admin"].execute("SELECT clock_timestamp() AS now").fetchone()["now"]

    class HostClock(datetime):
        reads = 0

        @classmethod
        def now(cls, _zone):
            cls.reads += 1
            return database_now + host_skew

    monkeypatch.setattr(parts, "datetime", HostClock)
    monkeypatch.setattr(parts, "manager_message_worker_configured", lambda: True)
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "test:heartbeat")
    monkeypatch.setattr(parts.config, "_conn_factory", lambda _: env["app"])
    monkeypatch.delenv("MANAGER_WORKER_STALE_SECONDS", raising=False)
    assert parts.manager_worker_delayed() is expected
    assert HostClock.reads == 0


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
