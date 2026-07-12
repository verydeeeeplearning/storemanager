"""Durable tenant-local /tick daily run admission (PLAN_08 quota slice)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

ConnFactory = Callable[[], Connection]


@dataclass(frozen=True)
class RunQuotaReservation:
    """One pre-driver admission decision for a durable run."""

    allowed: bool
    already_charged: bool
    usage_date: date
    max_runs_per_day: int
    runs_started: int


@dataclass(frozen=True)
class DailyRunQuotaStatus:
    """Tenant-visible daily run usage; monthly spend is deliberately outside this ledger."""

    usage_date: date
    max_runs_per_day: int
    runs_started_today: int

    @property
    def remaining_runs_today(self) -> int | None:
        if self.max_runs_per_day == 0:
            return None
        return max(self.max_runs_per_day - self.runs_started_today, 0)


def _today(cur: Any) -> date:
    cur.execute("SELECT timezone('Asia/Seoul', now())::date AS usage_date")
    row = cur.fetchone()
    assert row is not None
    return row["usage_date"]


def _max_runs_per_day(cur: Any, tenant_id: str) -> int:
    cur.execute(
        "SELECT max_runs_per_day FROM tenant_policies WHERE tenant_id=%s FOR SHARE",
        (tenant_id,),
    )
    row = cur.fetchone()
    return int(row["max_runs_per_day"]) if row is not None else 0


def _runs_started(cur: Any, tenant_id: str, usage_date: date) -> int:
    cur.execute(
        "SELECT runs_started FROM tenant_daily_run_usage WHERE tenant_id=%s AND usage_date=%s",
        (tenant_id, usage_date),
    )
    row = cur.fetchone()
    return int(row["runs_started"]) if row is not None else 0


class PostgresTenantRunQuota:
    """Atomic once-per-run charge before `/tick` invokes a driver.

    A zero cap preserves the existing policy default: no daily limit.  It still
    records the first execution of each run, so changing a policy later has an
    honest current-day baseline.  The charge key is `(tenant_id, run_id)`, not
    the calendar day, so a retry or durable resume is never charged twice.
    """

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def reserve(self, run_id: str, scope: Any) -> RunQuotaReservation:
        tenant_id = str(scope.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                usage_date = _today(cur)
                max_runs = _max_runs_per_day(cur, tenant_id)
                cur.execute(
                    "INSERT INTO tenant_run_quota_charges(tenant_id, run_id, usage_date) "
                    "VALUES (%s,%s,%s) ON CONFLICT (tenant_id, run_id) DO NOTHING "
                    "RETURNING usage_date",
                    (tenant_id, run_id, usage_date),
                )
                charge = cur.fetchone()
                if charge is None:
                    cur.execute(
                        "SELECT usage_date FROM tenant_run_quota_charges "
                        "WHERE tenant_id=%s AND run_id=%s",
                        (tenant_id, run_id),
                    )
                    existing = cur.fetchone()
                    assert existing is not None
                    charged_day = existing["usage_date"]
                    return RunQuotaReservation(
                        allowed=True,
                        already_charged=True,
                        usage_date=charged_day,
                        max_runs_per_day=max_runs,
                        runs_started=_runs_started(cur, tenant_id, charged_day),
                    )

                if max_runs == 0:
                    cur.execute(
                        "INSERT INTO tenant_daily_run_usage(tenant_id, usage_date, runs_started) "
                        "VALUES (%s,%s,1) ON CONFLICT (tenant_id, usage_date) DO UPDATE "
                        "SET runs_started=tenant_daily_run_usage.runs_started+1, updated_at=now() "
                        "RETURNING runs_started",
                        (tenant_id, usage_date),
                    )
                else:
                    cur.execute(
                        "INSERT INTO tenant_daily_run_usage(tenant_id, usage_date, runs_started) "
                        "VALUES (%s,%s,1) ON CONFLICT (tenant_id, usage_date) DO UPDATE "
                        "SET runs_started=tenant_daily_run_usage.runs_started+1, updated_at=now() "
                        "WHERE tenant_daily_run_usage.runs_started < %s "
                        "RETURNING runs_started",
                        (tenant_id, usage_date, max_runs),
                    )
                usage = cur.fetchone()
                if usage is None:
                    # Do not leave an unsuccessful reservation behind: a later tick can
                    # retry after a policy change, and no run is ever falsely charged.
                    cur.execute(
                        "DELETE FROM tenant_run_quota_charges WHERE tenant_id=%s AND run_id=%s",
                        (tenant_id, run_id),
                    )
                    return RunQuotaReservation(
                        allowed=False,
                        already_charged=False,
                        usage_date=usage_date,
                        max_runs_per_day=max_runs,
                        runs_started=_runs_started(cur, tenant_id, usage_date),
                    )
                return RunQuotaReservation(
                    allowed=True,
                    already_charged=False,
                    usage_date=usage_date,
                    max_runs_per_day=max_runs,
                    runs_started=int(usage["runs_started"]),
                )

    def status(self, scope: Any) -> DailyRunQuotaStatus:
        tenant_id = str(scope.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                usage_date = _today(cur)
                return DailyRunQuotaStatus(
                    usage_date=usage_date,
                    max_runs_per_day=_max_runs_per_day(cur, tenant_id),
                    runs_started_today=_runs_started(cur, tenant_id, usage_date),
                )
