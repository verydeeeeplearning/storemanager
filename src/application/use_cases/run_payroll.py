"""LAB-01 노무 use case — 법정값 로드 → 결정론 계산 → 급여명세서 영속 (PLAN_36 §7).

Clean Arch: 포트(StateRepository)·도메인(labor_payroll)에만 의존. 법정값은 RULE-DATA
(labor_rate_set, 전역)에서 로드해 코드가 *참조*만 한다(하드코딩 금지). 자동 제출 없음 —
신고/제출은 LaborerOutsourcingPort 핸드오프(R4). 본 use case는 계산·영속만 한다.
"""

from __future__ import annotations

import json
from uuid import uuid4

from src.domain.entities.payroll import PayrollInput, Payslip
from src.domain.errors import InsufficientInputError
from src.domain.interfaces.ports import Row, StateRepository, TenantScope
from src.domain.services.labor_payroll import LaborRateSet, compute_payslip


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
    )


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
    eligible_rows = [row for row in rows if _is_rate_row_visible_to_scope(row, scope)]
    if not eligible_rows:
        raise InsufficientInputError(
            f"labor_rate_set 미적재(effective_from={effective_from}) — 법정값 사람 승인 필요"
        )
    ordered = sorted(
        eligible_rows,
        key=lambda row: (
            0 if _is_tenant_override(row, scope) else 1,
            str(row.get("id", "")),
        ),
    )
    return _row_to_rate_set(ordered[0])


def _payslip_row(slip: Payslip, tenant_id: str) -> Row:
    return {
        "id": str(uuid4()),
        "tenant_id": tenant_id,
        "store_id": None,
        "staff_id": slip.staff_id,
        "month": slip.month,
        "items": json.dumps({k.value: v for k, v in slip.items.items()}),
        "deductions": json.dumps(dict(slip.deductions)),
        "gross": slip.gross,
        "net": slip.net,
        "rule_ref": slip.rule_ref,
    }


def run_payroll(
    *, inp: PayrollInput, repo: StateRepository, scope: TenantScope
) -> Payslip:
    """법정값 로드 → 결정론 급여 계산 → 명세서(초안) 영속. 제출/판단은 위임(R4 금지)."""
    rate_set = load_rate_set(
        effective_from=inp.rate_set_ref, repo=repo, scope=scope
    )
    slip = compute_payslip(inp, rate_set)
    repo.insert("payslips", _payslip_row(slip, scope.tenant_id), scope)
    return slip
