"""RUN-03 opportunity bounds across default-budget scheduler invocations.

Assumptions: a stable two-tenant catalog, one invocation per 60-second rotation
window, admitted quota, no competing leases/new older work, and immediate test
drivers. These are deterministic scheduling bounds, not a processing-time SLO.
The production composition, queue SQL, RLS, quota and failure writes stay active.
Only SQL ``now()`` and the scheduler's wall clock are supplied by the test clock.
"""

from __future__ import annotations

import json
import re
import time
from collections import Counter
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from src.infrastructure import composition
from src.infrastructure.kernel.run_queue import DEFAULT_OUTER_RETRY_POLICY, PostgresRunQueue
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.runtime.tick import DriveOutcome
from src.infrastructure.runtime.tick_policy import TENANT_ROTATION_WINDOW_SECONDS

from test.conftest import DB_STORE_A, DB_STORE_B, DB_TENANT_A, DB_TENANT_B

pytestmark = pytest.mark.integration
WINDOW = TENANT_ROTATION_WINDOW_SECONDS
START = datetime(2030, 1, 1, tzinfo=UTC)
_BARE_NOW = re.compile(r"(?<![\w.])now\(\)")


@dataclass
class _SchedulerClock:
    now: datetime = START

    def window(self, index):
        self.now = START + timedelta(seconds=index * WINDOW)

    def time(self):
        return self.now.timestamp()


def _clocked_factory(factory, clock):
    """Use real psycopg transactions with a controlled queue/deadline clock.

    This deliberately replaces only the clock expression, never predicates,
    ordering, limits, parameters, row values or returned query results. SQL
    literals are escaped by psycopg. Database-trigger audit timestamps retain
    the real database clock; they are not part of the scheduler oracle.
    """

    class ClockCursor(psycopg.Cursor):
        def execute(self, query, params=None, *, prepare=None, binary=None):
            if isinstance(query, str) and "now()" in query:
                # 독립된 now()만 바꾼다. `app.staff_contact_dispatch_now()` 같은 함수 이름
                # 끝의 now()까지 바꾸면 SQL이 깨지고 테넌트 처리 전체가 건너뛰어진다.
                literal = sql.Literal(clock.now).as_string(self.connection)
                query = _BARE_NOW.sub(lambda _m: literal, query)
            return super().execute(query, params, prepare=prepare, binary=binary)

    def connect():
        conn = factory()
        conn.cursor_factory = ClockCursor
        return conn

    return connect


@pytest.fixture
def scheduler(monkeypatch, app_conn_factory, admin_conn_factory):
    # Exercise the actual production defaults, including limit=1. Do not replace
    # rotate_tenants_for_fairness or the runner's global-attempt accounting.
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
    monkeypatch.setattr(
        composition.config, "_list_tenant_ids", lambda _: [DB_TENANT_A, DB_TENANT_B]
    )
    clock = _SchedulerClock()
    assert WINDOW == 60
    assert int(clock.time() // WINDOW) % 2 == 0  # A first, then B, then A.
    monkeypatch.setattr(time, "time", clock.time)
    factory = _clocked_factory(app_conn_factory, clock)

    def build(driver):
        runner = composition.build_tick_runtime(
            app_factory=factory,
            admin_factory=admin_conn_factory,
            driver=driver,
            dispatcher=lambda ref: ref,
        )
        assert runner is not None
        return runner

    return clock, factory, build


def _seed_runs(pg_admin):
    other_store = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'same tenant healthy')",
        (other_store, DB_TENANT_A),
    )
    runs = {name: str(uuid4()) for name in ("poison", "same_tenant", "other_tenant")}
    for index, (name, tenant, store) in enumerate(
        (
            ("poison", DB_TENANT_A, DB_STORE_A),
            ("same_tenant", DB_TENANT_A, other_store),
            ("other_tenant", DB_TENANT_B, DB_STORE_B),
        )
    ):
        pg_admin.execute(
            "INSERT INTO graph_runs(run_id,tenant_id,store_id,status,created_at) "
            "VALUES (%s,%s,%s,'created',%s)",
            (runs[name], tenant, store, START - timedelta(days=3 - index)),
        )
    return runs


def _row(pg_admin, run_id):
    return pg_admin.execute("SELECT * FROM graph_runs WHERE run_id=%s", (run_id,)).fetchone()


def _freeze_without_attempt(factory, scope, run_id, policy):
    queue = PostgresRunQueue(factory, outer_retry_policy=policy)
    [claim] = queue.claim_due("freeze-policy", scope, limit=1)
    assert claim.run_id == run_id
    assert queue.release(run_id, scope, worker_id=claim.lease_owner, run_version=claim.run_version)


def _assert_actual_budget(report, actual_attempts):
    assert report["live_runs_per_request"] == 1
    assert report["outer_driven"] == actual_attempts
    assert report["outer_claimed"] == actual_attempts
    assert len(actual_attempts) <= 1
    assert report["quota_denied"] == []
    assert report["outer_lease_lost"] == []
    assert report["outer_failure_recording_errors"] == []
    assert report["outer_deadline_exhausted"] is False


@pytest.mark.parametrize(
    "policy,expected_order,retry_delays,healthy_bound",
    [
        pytest.param(
            DEFAULT_OUTER_RETRY_POLICY,
            ("poison", "other_tenant", "poison", "poison", "same_tenant", "poison"),
            (30, 60, 120),
            5,
            id="default-backoff-opens-store-before-exhaustion",
        ),
        pytest.param(
            replace(DEFAULT_OUTER_RETRY_POLICY, max_retries=1),
            ("poison", "other_tenant", "poison", "same_tenant"),
            (30,),
            4,
            id="frozen-smaller-allowance-exhausts-before-next-store",
        ),
    ],
)
def test_poisoned_oldest_run_has_bounded_store_and_tenant_delay(
    seed_tenants,
    pg_admin,
    scope_a,
    scheduler,
    policy,
    expected_order,
    retry_delays,
    healthy_bound,
):
    """Derivation at t=0,60,... with the default global one-attempt budget:

    Default: A fails at 0 (due 30), B finishes at 60, A fails at 120 (due
    180) and 180 (due 300). At 240 backoff exposes A's second store; at
    300 A exhausts. Both healthy runs finish within five invocations.
    Frozen R=1: A fails at 0, B finishes at 60, A exhausts at 120; A's
    second store finishes at 180, within four invocations. Replacement
    production queues use R=3 but cannot increase that frozen allowance.
    """
    clock, factory, build = scheduler
    runs = _seed_runs(pg_admin)
    _freeze_without_attempt(factory, scope_a, runs["poison"], policy)
    assert _row(pg_admin, runs["poison"])["outer_failure_count"] == 0
    frozen = json.loads(json.dumps(asdict(policy)))
    attempts = []

    def driver(run, scope):
        attempts.append((run.run_id, run.run_version))
        if run.run_id == runs["poison"]:
            raise TimeoutError("poisoned oldest run")
        return DriveOutcome(True, "fairness.healthy.done")

    runner = build(driver)
    healthy_finished = {}
    failure_count = 0
    for index, expected in enumerate(expected_order):
        clock.window(index)
        before = len(attempts)
        report = runner()  # production creates a fresh queue on every invocation
        actual = [run_id for run_id, _ in attempts[before:]]
        _assert_actual_budget(report, actual)
        assert actual == [runs[expected]]
        row = _row(pg_admin, runs["poison"])
        assert row["outer_retry_policy"] == frozen
        if expected == "poison":
            failure_count += 1
            assert row["outer_failure_count"] == failure_count
            assert row["last_failure"]["retry_count"] == failure_count
            assert row["last_failure_at"] == clock.now
            terminal = failure_count > policy.max_retries
            assert report["outer_failed"] == ([runs["poison"]] if terminal else [])
            assert report["completed"] == ([runs["poison"]] if terminal else [])
            assert report["outer_retry_scheduled"] == ([] if terminal else [runs["poison"]])
            assert report["advanced"] == []  # attempts are not successful advancement
            if terminal:
                assert row["status"] == row["termination_reason"] == "timed_out"
                assert row["retry_not_before"] is None
            else:
                assert row["retry_not_before"] == clock.now + timedelta(
                    seconds=retry_delays[failure_count - 1]
                )
        else:
            healthy_finished[expected] = index + 1
            assert report["completed"] == report["advanced"] == [runs[expected]]
            assert report["outer_retry_scheduled"] == report["outer_failed"] == []
            if expected == "same_tenant" and policy.max_retries == 3:
                assert row["retry_not_before"] > clock.now  # backoff, not terminal bypass
                assert row["status"] == "created"
        if index == 0:
            assert _row(pg_admin, runs["other_tenant"])["lease_owner"] is None
            assert _row(pg_admin, runs["same_tenant"])["lease_owner"] is None

    assert healthy_finished == {"other_tenant": 2, "same_tenant": healthy_bound}
    assert max(healthy_finished.values()) <= healthy_bound
    counts = Counter(run_id for run_id, _ in attempts)
    assert counts == {
        runs["poison"]: policy.max_retries + 1,
        runs["same_tenant"]: 1,
        runs["other_tenant"]: 1,
    }
    assert len(attempts) == len(set(attempts))  # no generation replay
    checkpoints = PostgresRunStateStore(factory).checkpoints(runs["poison"], scope_a)
    assert checkpoints == [
        *("runtime.run_failure.retry_scheduled" for _ in range(policy.max_retries)),
        "runtime.run_failure.terminal",
    ]
    # Both tenants receive another opportunity after exhaustion; none can replay.
    for index in range(len(expected_order), len(expected_order) + 2):
        clock.window(index)
        before = len(attempts)
        report = runner()
        _assert_actual_budget(report, [run_id for run_id, _ in attempts[before:]])
        assert report["outer_driven"] == report["completed"] == report["outer_failed"] == []


def test_expired_final_lease_terminalization_is_not_a_new_attempt(
    seed_tenants,
    pg_admin,
    scope_a,
    scheduler,
):
    """A crashed request spends its one start; lease cleanup spends no new start.

    B has first opportunity in window 1, and A's other store in window 2
    while the poisoned run remains leased. At the default 600-second expiry
    (window 10), cleanup terminalizes its frozen R=0 final attempt. The
    current report's failed/completed lists describe driven rows, so the
    terminalization oracle must also read its durable row and checkpoint.
    """
    clock, factory, build = scheduler
    runs = _seed_runs(pg_admin)
    _freeze_without_attempt(
        factory, scope_a, runs["poison"], replace(DEFAULT_OUTER_RETRY_POLICY, max_retries=0)
    )
    attempts = []

    def driver(run, scope):
        attempts.append(run.run_id)
        if run.run_id == runs["poison"]:
            # BaseException escapes the failure classifier, leaving an abandoned
            # lease. Actual process-death coverage lives in test_outer_run_retry_pg.
            raise SystemExit("simulate abandoned final invocation")
        return DriveOutcome(True, "fairness.healthy.done")

    runner = build(driver)
    with pytest.raises(SystemExit):
        runner()
    assert attempts == [runs["poison"]]
    abandoned = _row(pg_admin, runs["poison"])
    assert abandoned["outer_failure_count"] == 0
    assert abandoned["lease_expires_at"] == START + timedelta(seconds=600)
    expiry_window = 600 // WINDOW
    for index in range(1, expiry_window + 3):
        clock.window(index)
        before = len(attempts)
        report = runner()
        _assert_actual_budget(report, attempts[before:])
        expected = {1: "other_tenant", 2: "same_tenant"}.get(index)
        assert report["outer_driven"] == ([runs[expected]] if expected else [])
        assert report["completed"] == ([runs[expected]] if expected else [])
        assert report["outer_failed"] == report["outer_retry_scheduled"] == []
        row = _row(pg_admin, runs["poison"])
        if index < expiry_window:
            assert row["outer_failure_count"] == 0
            assert row["lease_owner"] == abandoned["lease_owner"]
        else:
            assert row["outer_failure_count"] == 1
            assert row["status"] == row["termination_reason"] == "timed_out"
            assert row["lease_owner"] is None
    assert Counter(attempts) == {run_id: 1 for run_id in runs.values()}
    checkpoints = PostgresRunStateStore(factory).checkpoints(runs["poison"], scope_a)
    assert checkpoints == ["runtime.lease_expired.terminal"]
