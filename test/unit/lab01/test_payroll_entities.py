import pytest
from src.domain.entities.payroll import (
    LaborerHandoff,
    LaborFilingDraft,
    PayItem,
    PayrollInput,
    Payslip,
)
from src.domain.errors import InvalidValue


def test_payroll_input_rejects_nonpositive_wage():
    with pytest.raises(InvalidValue):
        PayrollInput(staff_id="s1", month="2026-06", hourly_wage=0, rate_set_ref="2026")


def test_payroll_input_requires_rate_set_ref():
    with pytest.raises(InvalidValue):
        PayrollInput(staff_id="s1", month="2026-06", hourly_wage=10000, rate_set_ref=" ")


def test_payslip_net_must_match_gross_minus_deductions():
    with pytest.raises(InvalidValue):
        Payslip(
            staff_id="s1",
            month="2026-06",
            items={PayItem.BASE: 100000},
            deductions={"pension": 5000},
            gross=100000,
            net=100000,  # 틀림: 95000이어야
        )


def test_payslip_consistent_net_ok():
    slip = Payslip(
        staff_id="s1",
        month="2026-06",
        items={PayItem.BASE: 100000},
        deductions={"pension": 5000},
        gross=100000,
        net=95000,
    )
    assert slip.net == 95000


def test_filing_draft_rejects_non_draft_status():
    with pytest.raises(InvalidValue):
        LaborFilingDraft(kind="4대보험", payload_ref="ref", status="submitted")


def test_handoff_requires_action_and_reason():
    with pytest.raises(InvalidValue):
        LaborerHandoff(action="", reason="x")
    with pytest.raises(InvalidValue):
        LaborerHandoff(action="filing_submit", reason="")
