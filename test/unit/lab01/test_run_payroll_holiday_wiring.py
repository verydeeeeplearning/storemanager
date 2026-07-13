"""run_payroll이 휴일 캘린더에서 holiday_dates를 로드해 compute_payslip에 전달 (PLAN_36 Phase6).

기존 버그: run_payroll이 holiday_dates를 넘기지 않아 휴일수당이 항상 0이었다. 캘린더 소스
(holiday_calendar 테이블 → frozenset[date]) 배선을 강제하고, 미적재 시 fail-closed 한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import pytest
from src.application.use_cases.run_payroll import load_holiday_dates, run_payroll
from src.domain.entities.payroll import PayItem, PayrollInput
from src.domain.entities.shift import Shift
from src.domain.errors import InsufficientInputError
from src.domain.interfaces.ports import Row, TenantScope

_EFF = "2026-01-01"


@dataclass(frozen=True)
class _Scope:
    tenant_id: str

    def apply(self, conn: Any) -> None:
        return None


class _Repo:
    def __init__(self, rate_rows: list[Row], holiday_rows: list[Row]) -> None:
        self._rate_rows = rate_rows
        self._holiday_rows = holiday_rows
        self.inserted: list[tuple[str, Row]] = []

    def query(self, entity: str, filter: Row, scope: TenantScope) -> list[Row]:
        if entity == "labor_rate_set":
            return list(self._rate_rows)
        if entity == "holiday_calendar":
            return list(self._holiday_rows)
        raise AssertionError(f"unexpected entity: {entity}")

    def insert(self, entity: str, row: Row, scope: TenantScope) -> Row:
        self.inserted.append((entity, row))
        return row


def _rate_row() -> Row:
    return {
        "id": "r1",
        "tenant_id": None,
        "effective_from": _EFF,
        "pension_rate": 0.05,
        "health_rate": 0.03,
        "employment_rate": 0.01,
        "overtime_premium": 0.5,
        "night_premium": 0.5,
        "holiday_premium": 0.5,
        "weekly_holiday_threshold_hours": 15,
        "daily_regular_hours": 8,
        "long_term_care_rate": 0.005,
        "minimum_wage_hourly": 9000,
        "review_status": "approved",
    }


def _holiday_row(d: date, kind: str = "public") -> Row:
    return {
        "id": f"h-{d}-{kind}",
        "tenant_id": None,
        "calendar_date": d,
        "kind": kind,
        "review_status": "approved",
    }


def _input() -> PayrollInput:
    return PayrollInput(
        staff_id="staff-1",
        month="2026-05",
        hourly_wage=10000,
        rate_set_ref=_EFF,
        worked_shifts=(
            Shift(
                shift_id="s1",
                staff_id="staff-1",
                start_at=datetime(2026, 5, 5, 10),
                end_at=datetime(2026, 5, 5, 18),  # 8h, 공휴일
            ),
        ),
        regular_headcount=5,
    )


def test_run_payroll_wires_holiday_dates_from_calendar():
    repo = _Repo([_rate_row()], [_holiday_row(date(2026, 5, 5))])
    scope = _Scope("11111111-1111-1111-1111-111111111111")
    slip = run_payroll(inp=_input(), repo=repo, scope=scope)
    # 현재 버그(holiday_dates 미전달)면 0. 배선되면 8h*10000*0.5 = 40000.
    assert slip.items[PayItem.HOLIDAY] == 40000


def test_load_holiday_dates_separates_kinds():
    repo = _Repo(
        [_rate_row()],
        [
            _holiday_row(date(2026, 5, 5), "public"),
            _holiday_row(date(2026, 5, 1), "laborers_day"),
        ],
    )
    public, laborers = load_holiday_dates(repo=repo, scope=_Scope("t"))
    assert date(2026, 5, 5) in public
    assert date(2026, 5, 1) in laborers
    assert date(2026, 5, 1) not in public


def test_missing_holiday_calendar_fails_closed():
    repo = _Repo([_rate_row()], [])
    with pytest.raises(InsufficientInputError):
        load_holiday_dates(repo=repo, scope=_Scope("t"))
