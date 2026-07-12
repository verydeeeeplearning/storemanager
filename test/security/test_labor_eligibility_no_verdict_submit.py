"""LAB-01 자격 판정 보안 불변식 — 자동 판정-제출 금지(R4) + 노무사 위임 + cross-tenant 격리.

AI는 결정론 자격 *계산*만 한다. 근로자성 판단·자격 분쟁은 LaborerOutsourcingPort.handoff로만
위임된다(자격·법적책임). 자격 판정 결과가 코드 경로로 근로자에게 자동 제출·확정될 수 없음을,
그리고 타 테넌트 요율이 격리됨을 강제한다.
"""

from dataclasses import FrozenInstanceError, dataclass
from datetime import date
from typing import Any

import pytest
from src.domain.entities.payroll import EligibilityDetermination
from src.domain.entities.shift import StaffProfile
from src.domain.errors import InsufficientInputError
from src.domain.interfaces import ports
from src.domain.interfaces.ports import Row, TenantScope


@dataclass(frozen=True)
class _Scope:
    tenant_id: str

    def apply(self, conn: Any) -> None:
        return None


class _Repo:
    def __init__(self, rows: list[Row]) -> None:
        self._rows = rows

    def query(self, entity: str, filter: Row, scope: TenantScope) -> list[Row]:
        return list(self._rows)

    def insert(self, entity: str, row: Row, scope: TenantScope) -> Row:
        raise AssertionError("자격 판정 use case는 insert 하지 않는다(계산 전용)")


def _rate_row(tenant_id: object) -> Row:
    return {
        "id": "r1",
        "tenant_id": tenant_id,
        "effective_from": "2026-01-01",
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
        "annual_leave_min_attendance_rate": 0.8,
        "severance_min_service_days": 365,
    }


@pytest.mark.security
def test_eligibility_module_has_no_auto_submit_path():
    from src.domain.services import labor_eligibility

    public = {n for n in dir(labor_eligibility) if not n.startswith("_")}
    assert not any("submit" in n.lower() for n in public)


@pytest.mark.security
def test_dispute_escalation_only_via_outsourcing_port():
    assert hasattr(ports, "LaborerOutsourcingPort")
    assert hasattr(ports.LaborerOutsourcingPort, "handoff")
    from src.application.use_cases import run_labor_eligibility as uc

    # 분쟁/판단 위임은 handoff seam 하나뿐 — 직접 '제출/확정' 함수는 없다.
    public = {n for n in dir(uc) if not n.startswith("_")}
    assert "escalate_eligibility_dispute" in public
    assert not any("submit" in n.lower() or "confirm" in n.lower() for n in public)


@pytest.mark.security
def test_determination_is_frozen_value_without_submit_capability():
    det = EligibilityDetermination(
        annual_leave_eligible=True,
        severance_eligible=True,
        reasons=("weekly_ok",),
        rule_ref="ref",
    )
    assert not any(
        "submit" in n.lower() or "commit" in n.lower() for n in dir(det)
    )
    with pytest.raises(FrozenInstanceError):
        det.annual_leave_eligible = False  # type: ignore[misc]  # frozen


@pytest.mark.security
def test_cross_tenant_rate_override_not_visible_to_other_scope():
    from src.application.use_cases.run_labor_eligibility import run_labor_eligibility

    # 테넌트 B override만 존재(전역 없음) → 테넌트 A scope는 읽지 못하고 fail-closed(격리).
    repo = _Repo([_rate_row("bbbb-2222")])
    scope_a = _Scope("aaaa-1111")
    profile = StaffProfile(staff_id="s1", hire_date=date(2025, 1, 1))
    with pytest.raises(InsufficientInputError):
        run_labor_eligibility(
            profile=profile,
            reference_date=date(2026, 6, 1),
            weekly_contracted_hours=20.0,
            attendance_rate=0.95,
            rate_set_ref="2026-01-01",
            repo=repo,
            scope=scope_a,
        )
