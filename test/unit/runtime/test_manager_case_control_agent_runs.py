from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

from src.infrastructure.runtime.manager_case_control import PostgresManagerCaseControlCoordinator


def test_stop_finds_the_exact_native_case_runs_even_without_public_run_refs():
    tenant, store, case_id, run_id = (str(uuid4()) for _ in range(4))
    case = SimpleNamespace(tenant_id=tenant, store_id=store, case_id=case_id, run_refs=())
    calls = []

    class Cursor:
        rowcount = 1

        def execute(self, sql, params):
            calls.append((sql, params))
            self.sql = sql

        def fetchall(self):
            if "FROM agent_manager_wakeups" in self.sql:
                return [{"run_id": run_id}]
            return [
                {
                    "run_id": run_id,
                    "status": "created",
                    "run_version": 2,
                    "lease_owner": None,
                    "lease_expires_at": None,
                    "stop_requested_at": None,
                    "stop_requested_run_version": None,
                }
            ]

    assert PostgresManagerCaseControlCoordinator._stop_runs(
        Cursor(), case, SimpleNamespace(tenant_id=tenant), "stop", "human-owner", datetime.now(UTC)
    )
    assert calls[0][1] == (tenant, store, case_id)
    # Stopping a Case also stops its morning-check runs (PLAN70 7.8, p7h) and the runs of a
    # derived task (PLAN71 R2, RM-02): a derived child Case is stopped like any other Case.
    assert (
        "kind IN ('scheduled','source_receipt','responsibility_round','morning_check',"
        "'derived_task')" in calls[0][0]
    )
    assert calls[1][1] == (tenant, [run_id])
    assert "status='cancelled'" in calls[2][0]


def test_a_claimed_created_run_gets_a_stop_request_and_keeps_its_live_lease():
    """The tick worker executes claimed mgr01 agent runs while they are still `created`."""
    tenant, store, case_id, run_id = (str(uuid4()) for _ in range(4))
    case = SimpleNamespace(tenant_id=tenant, store_id=store, case_id=case_id, run_refs=())
    now = datetime.now(UTC)
    calls = []

    class Cursor:
        rowcount = 1

        def execute(self, sql, params):
            calls.append((sql, params))
            self.sql = sql

        def fetchall(self):
            if "FROM agent_manager_wakeups" in self.sql:
                return [{"run_id": run_id}]
            return [
                {
                    "run_id": run_id,
                    "status": "created",
                    "run_version": 1,
                    "lease_owner": "manager-demo-tick",
                    "lease_expires_at": now + timedelta(minutes=5),
                    "stop_requested_at": None,
                    "stop_requested_run_version": None,
                }
            ]

    confirmed = PostgresManagerCaseControlCoordinator._stop_runs(
        Cursor(), case, SimpleNamespace(tenant_id=tenant), "takeover", "service", now
    )
    statements = [sql for sql, _ in calls]
    assert confirmed is False
    assert any("SET stop_requested_at=%s" in sql for sql in statements)
    # No cancellation under the worker: status and lease stay until it reaches a step boundary.
    assert not any(
        "status='cancelled'" in sql or "status='cancelling'" in sql for sql in statements
    )
    assert any("manager.takeover.stop_requested" in str(params) for _, params in calls)
