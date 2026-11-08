"""LAB-01 노무 use case — 법정값 로드 → 결정론 계산 → 급여명세서 영속 (PLAN_36 §7).

Clean Arch: 포트(StateRepository)·도메인(labor_payroll)에만 의존. 법정값은 RULE-DATA
(labor_rate_set, 전역)에서 로드해 코드가 *참조*만 한다(하드코딩 금지). 자동 제출 없음 —
신고/제출은 LaborerOutsourcingPort 핸드오프(R4). 본 use case는 계산·영속만 한다.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date
from uuid import uuid4

from src.domain.entities.payroll import PayrollInput, Payslip
from src.domain.errors import InsufficientInputError
from src.domain.interfaces.ports import Row, StateRepository, TenantScope
from src.domain.services.labor_payroll import LaborRateSet, compute_payslip


def _opt_float(value: object) -> float | None:
    return None if value is None else float(value)  # type: ignore[arg-type]


def _opt_int(value: object) -> int | None:
    return None if value is None else int(value)  # type: ignore[call-overload]


def _row_to_rate_set(row: Row) -> LaborRateSet:
    return LaborRateSet(
        effective_from=row["effective_from"],
        pension_rate=float(row["pension_rate"]),
        health_rate=float(row["health_rate"]),
        employment_rate=float(row["employment_rate"]),
        overtime_premium=float(row["overtime_premium"]),
        night_premium=float(row["night_premium"]),
        holiday_premium=float(row["holiday_premium"]),
        weekly_holiday_threshold_hours=float(row["weekly_holiday_threshold_hours"]),
        daily_regular_hours=float(row["daily_regular_hours"]),
        long_term_care_rate=_opt_float(row.get("long_term_care_rate")),
        minimum_wage_hourly=_opt_int(row.get("minimum_wage_hourly")),
        annual_leave_min_attendance_rate=_opt_float(row.get("annual_leave_min_attendance_rate")),
        severance_min_service_days=_opt_int(row.get("severance_min_service_days")),
    )


def _to_date(value: object) -> date:
    """PG date(그대로) 또는 ISO 문자열(YYYY-MM-DD) → date."""
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def load_holiday_dates(
    *, repo: StateRepository, scope: TenantScope
) -> tuple[frozenset[date], frozenset[date]]:
    """휴일 캘린더 로드 → (공휴일, 근로자의날) frozenset. labor_rate_set과 동일 RULE-DATA 패턴.

    미적재(빈 캘린더) 시 추정 금지 → InsufficientInputError(사람 승인 요청). kind='laborers_day'는
    근로자의날(규모 무관 유급휴일 특례), 그 외('public')는 관공서 공휴일이다.
    """
    rows = repo.query("holiday_calendar", {}, scope)
    visible = [
        row
        for row in rows
        if _is_rate_row_visible_to_scope(row, scope) and row.get("review_status") == "approved"
    ]
    if not visible:
        raise InsufficientInputError(
            "승인된 holiday_calendar 미적재 — 공휴일/근로자의날 캘린더 사람 승인 필요(추정 금지)"
        )
    public = frozenset(
        _to_date(row["calendar_date"]) for row in visible if row.get("kind") != "laborers_day"
    )
    laborers = frozenset(
        _to_date(row["calendar_date"]) for row in visible if row.get("kind") == "laborers_day"
    )
    return public, laborers


def _is_tenant_override(row: Row, scope: TenantScope) -> bool:
    tenant_id = row.get("tenant_id")
    return tenant_id is not None and str(tenant_id) == scope.tenant_id


def _is_rate_row_visible_to_scope(row: Row, scope: TenantScope) -> bool:
    tenant_id = row.get("tenant_id")
    return tenant_id is None or str(tenant_id) == scope.tenant_id


def load_rate_set(
    *, effective_from: str, repo: StateRepository, scope: TenantScope
) -> LaborRateSet:
    """법정값 버전 로드. 미존재 시 추정 금지 → InsufficientInputError(사람 적재 요청)."""
    rows = repo.query("labor_rate_set", {"effective_from": effective_from}, scope)
    eligible_rows = [
        row
        for row in rows
        if _is_rate_row_visible_to_scope(row, scope) and row.get("review_status") == "approved"
    ]
    if not eligible_rows:
        raise InsufficientInputError(
            f"승인된 labor_rate_set 미적재(effective_from={effective_from}) — 법정값 사람 승인 필요"
        )
    ordered = sorted(
        eligible_rows,
        key=lambda row: (
            0 if _is_tenant_override(row, scope) else 1,
            str(row.get("id", "")),
        ),
    )
    return _row_to_rate_set(ordered[0])


def _payslip_row(slip: Payslip, tenant_id: str, store_id: str | None = None) -> Row:
    return {
        "id": str(uuid4()),
        "tenant_id": tenant_id,
        "store_id": store_id,
        "staff_id": slip.staff_id,
        "month": slip.month,
        "items": json.dumps({k.value: v for k, v in slip.items.items()}),
        "deductions": json.dumps(dict(slip.deductions)),
        "gross": slip.gross,
        "net": slip.net,
        "rule_ref": slip.rule_ref,
    }


def run_payroll(
    *,
    inp: PayrollInput,
    repo: StateRepository,
    scope: TenantScope,
    store_id: str | None = None,
    extra_columns: Mapping[str, object] | None = None,
) -> Payslip:
    """법정값·휴일 캘린더 로드 → 결정론 급여 계산 → 명세서(초안) 영속. 제출/판단은 위임(R4 금지).

    `extra_columns` 는 명세서 revision 근거(입력 해시, 반영한 정정)를 같은 행에 함께 저장한다.
    """
    rate_set = load_rate_set(effective_from=inp.rate_set_ref, repo=repo, scope=scope)
    public_holidays, laborers_days = load_holiday_dates(repo=repo, scope=scope)
    slip = compute_payslip(
        inp, rate_set, holiday_dates=public_holidays, laborers_day_dates=laborers_days
    )
    row = {**_payslip_row(slip, scope.tenant_id, store_id), **(extra_columns or {})}
    repo.insert("payslips", row, scope)
    return slip
