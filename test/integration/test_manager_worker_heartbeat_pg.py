"""PLAN68 D68-17: the manager tick leaves a liveness row that the intake screen can trust.

Configuration is not liveness. These tests drive the maintenance role and the app reader, and
check that only a clean tick moves the last success time. The tick-driven tests that used the old
stage worker were removed in PLAN70 8.4.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta
from uuid import uuid4

import psycopg
import pytest
from src.domain.services.manager_worker_liveness import is_worker_delayed
from src.infrastructure.composition import parts
from src.infrastructure.persistence.manager_worker_heartbeat import (
    manager_worker_liveness_snapshot,
    record_manager_worker_heartbeat,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

from test.integration.test_manager_message_processing_pg import env as env

pytestmark = pytest.mark.integration


@pytest.fixture
def maintenance(admin_conn_factory):
    @contextmanager
    def connect():
        with admin_conn_factory() as conn, conn.transaction():
            conn.execute("SET LOCAL ROLE manager_message_maintenance")
            yield conn

    return connect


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


# --- 지연 판단이 세는 재개 약속 종류 -------------------------------------------------------
# native 매니저는 case_agent_followup 과 responsibility_round 약속을 같은 tick 단계에서 claim 한다.
# 기한이 지났는데 워커가 처리하지 않으면 oldest_due_wait_seconds 에 잡혀야 한다.

_HOUR = 3600


def _insert_commitment(
    admin, tenant_id: str, *, purpose: str, due_ago: int, status: str = "active"
) -> str:
    """약속 한 건을 직접 넣는다.

    이 약속의 대상(Case, 책임, 수락 근거)을 만드는 제품 경로는 이 시험의 관심사가 아니다. 하트비트
    함수가 세는 것은 원장 행뿐이므로, 대상 검증 트리거와 외래 키는 superuser 시험 장치로 건너뛴다.
    """

    commitment_id = str(uuid4())
    subject_kind = "responsibility" if purpose == "responsibility_round" else "manager_case"
    closed = "now()" if status != "active" else "NULL"
    with admin.transaction():
        admin.execute("SET LOCAL session_replication_role = replica")
        admin.execute(
            "INSERT INTO agent_wakeup_commitments(tenant_id,commitment_id,subject_kind,subject_id,"
            "purpose,due_at,status,version,source_ref,reason_code,created_by,created_at,closed_at) "
            "VALUES (%s,%s,%s,%s,%s,now()-make_interval(secs => %s),%s,1,%s,'hb_fixture',"
            f"'hb-fixture',now()-make_interval(secs => %s),{closed})",
            (
                tenant_id,
                commitment_id,
                subject_kind,
                str(uuid4()),
                purpose,
                due_ago,
                status,
                f"hb-fixture:{commitment_id}",
                due_ago + _HOUR,
            ),
        )
    return commitment_id


def _oldest_due_wait(maintenance) -> int | None:
    return record_manager_worker_heartbeat(maintenance, success=True).oldest_due_wait_seconds


@pytest.mark.parametrize(
    "purpose",
    ["case_monitoring_recheck", "case_reassessment", "responsibility_round", "case_agent_followup"],
)
def test_an_overdue_unclaimed_promise_of_every_purpose_is_reported_as_waiting(
    seed_tenants, pg_admin, maintenance, purpose
):
    assert _oldest_due_wait(maintenance) is None
    _insert_commitment(pg_admin, seed_tenants["tenant_a"], purpose=purpose, due_ago=_HOUR)
    waited = _oldest_due_wait(maintenance)
    assert waited is not None
    assert _HOUR <= waited < _HOUR + 120


def test_the_oldest_promise_decides_the_wait_across_purposes(seed_tenants, pg_admin, maintenance):
    tenant = seed_tenants["tenant_a"]
    _insert_commitment(pg_admin, tenant, purpose="case_agent_followup", due_ago=2 * _HOUR)
    _insert_commitment(pg_admin, tenant, purpose="case_monitoring_recheck", due_ago=_HOUR)
    waited = _oldest_due_wait(maintenance)
    assert waited is not None
    assert 2 * _HOUR <= waited < 2 * _HOUR + 120


@pytest.mark.parametrize("purpose", ["case_agent_followup", "responsibility_round"])
def test_a_promise_that_is_not_due_or_already_closed_is_not_waiting(
    seed_tenants, pg_admin, maintenance, purpose
):
    tenant = seed_tenants["tenant_a"]
    _insert_commitment(pg_admin, tenant, purpose=purpose, due_ago=-_HOUR)
    for status in ("consumed", "cancelled", "superseded"):
        _insert_commitment(pg_admin, tenant, purpose=purpose, due_ago=_HOUR, status=status)
    assert _oldest_due_wait(maintenance) is None
