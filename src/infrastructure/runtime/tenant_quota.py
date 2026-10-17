"""Durable tenant-local /tick daily run admission (PLAN_08 quota slice)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from src.domain.services.loop_limits import effective_daily_run_cap

ConnFactory = Callable[[], Connection]


@dataclass(frozen=True)
class RunQuotaReservation:
    """One pre-driver admission decision for a durable run."""

    allowed: bool
    already_charged: bool
    usage_date: date
    max_runs_per_day: int
    """실제로 적용한 하루 run 수 상한. 정책이 비어 있으면 시스템 천장이다."""
    runs_started: int
    system_ceiling: bool = False
    """상한이 정책이 아니라 시스템 천장(정책 0)에서 왔는가."""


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


def reserve_run_quota_from_cursor(cur: Any, *, tenant_id: str, run_id: str) -> RunQuotaReservation:
    """Reserve the existing daily run ledger inside a caller-owned transaction."""

    usage_date = _today(cur)
    policy_cap = _max_runs_per_day(cur, tenant_id)
    # 정책 0 은 '제한 없음'이 아니라 '정하지 않음'이다. 비어 있어도 시스템 천장이 있다(P71 loop).
    max_runs = effective_daily_run_cap(policy_cap)
    cur.execute(
        "INSERT INTO tenant_run_quota_charges(tenant_id, run_id, usage_date) "
        "VALUES (%s,%s,%s) ON CONFLICT (tenant_id, run_id) DO NOTHING "
        "RETURNING usage_date",
        (tenant_id, run_id, usage_date),
    )
    charge = cur.fetchone()
    if charge is None:
        cur.execute(
            "SELECT usage_date FROM tenant_run_quota_charges WHERE tenant_id=%s AND run_id=%s",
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
            system_ceiling=policy_cap == 0,
        )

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
            system_ceiling=policy_cap == 0,
        )
    return RunQuotaReservation(
        allowed=True,
        already_charged=False,
        usage_date=usage_date,
        max_runs_per_day=max_runs,
        runs_started=int(usage["runs_started"]),
        system_ceiling=policy_cap == 0,
    )


class PostgresTenantRunQuota:
    """Atomic once-per-run charge before `/tick` invokes a driver.

    A zero cap means the tenant has not chosen a limit; the system ceiling in
    ``loop_limits`` applies instead of "unlimited" (P71 loop).  The first execution
    of each run is still recorded, so changing a policy later has an honest
    current-day baseline.  The charge key is `(tenant_id, run_id)`, not
    the calendar day, so a retry or durable resume is never charged twice.
    """

    def __init__(self, conn_factory: ConnFactory) -> None:
        self._connect = conn_factory

    def reserve(self, run_id: str, scope: Any) -> RunQuotaReservation:
        tenant_id = str(scope.tenant_id)
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return reserve_run_quota_from_cursor(cur, tenant_id=tenant_id, run_id=run_id)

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
