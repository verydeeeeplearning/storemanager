"""근태 예외·급여영향 판정 — 진단 #21 발산 조사 A등급 2건의 회귀 고정.

가장 중요한 테스트는 `TestUnscheduledWorkIsPaid`다. 라벨이 급여 엔진과 어긋났던
사건이라, 주장을 되풀이하는 대신 **급여 엔진에 실제로 물어본다**.
"""

from __future__ import annotations

from datetime import datetime

import pytest
from src.domain.entities.payroll import PayItem, PayrollInput
from src.domain.entities.shift import Shift
from src.domain.services.attendance_exception import (
    EXCEPTION_STATUSES,
    attendance_exception_affects_payroll,
    is_attendance_exception,
)
from src.domain.services.labor_payroll import LaborRateSet, compute_payslip
from src.domain.value_objects.attendance import AttendanceStatus


class TestExceptionMembership:
    def test_on_time_is_the_only_non_exception(self) -> None:
        assert not is_attendance_exception(AttendanceStatus.ON_TIME)
        assert EXCEPTION_STATUSES == frozenset(AttendanceStatus) - {AttendanceStatus.ON_TIME}

    @pytest.mark.parametrize("status", sorted(EXCEPTION_STATUSES, key=str))
    def test_every_other_status_is_an_exception(self, status: AttendanceStatus) -> None:
        assert is_attendance_exception(status)

    def test_sick_leave_and_unscheduled_are_not_silently_dropped(self) -> None:
        """회귀 고정: 일일 요약이 이 둘을 빼서 '예외 없음'으로 보고하던 사건."""
        assert is_attendance_exception(AttendanceStatus.SICK_LEAVE)
        assert is_attendance_exception(AttendanceStatus.UNSCHEDULED)

    def test_the_set_tracks_the_enum_rather_than_a_copied_list(self) -> None:
        """상태가 추가되면 자동으로 예외에 포함된다 — 손으로 옮겨 적어 빠뜨리지 않게."""
        assert len(EXCEPTION_STATUSES) == len(AttendanceStatus) - 1


class TestPayrollImpact:
    def test_unscheduled_work_demands_payroll_review(self) -> None:
        """회귀 고정: '급여 영향 없음'으로 표시하던 유일한 상태."""
        assert attendance_exception_affects_payroll(AttendanceStatus.UNSCHEDULED)

    @pytest.mark.parametrize("status", sorted(EXCEPTION_STATUSES, key=str))
    def test_every_exception_demands_payroll_review(self, status: AttendanceStatus) -> None:
        assert attendance_exception_affects_payroll(status)

    def test_on_time_needs_no_review(self) -> None:
        assert not attendance_exception_affects_payroll(AttendanceStatus.ON_TIME)


class TestUnscheduledWorkIsPaid:
    """라벨의 전제를 급여 엔진에 직접 물어본다.

    라벨이 "영향 없음"이라 말하려면 급여 엔진이 그 시간을 빼야 한다. 빼지 않는다.
    """

    RATES = LaborRateSet(
        effective_from="2026-01-01",
        pension_rate=0.05,
        health_rate=0.03,
        employment_rate=0.01,
        long_term_care_rate=0.005,
        minimum_wage_hourly=9_000,
    )

    def test_a_shift_carries_no_scheduled_flag_at_all(self) -> None:
        """구조적 증거: 급여 단위에 planned 개념이 없으므로 스케줄 유무로 뺄 수 없다."""
        assert not {"planned", "planned_start", "scheduled"} & set(Shift.__dataclass_fields__)

    def test_worked_hours_are_paid_regardless_of_any_schedule(self) -> None:
        """스케줄 없이 4시간 일한 세션이 그대로 지급되는지 급여 엔진에 직접 묻는다."""
        shift = Shift(
            shift_id="unscheduled-1",
            staff_id="staff-1",
            start_at=datetime(2026, 6, 15, 9),
            end_at=datetime(2026, 6, 15, 13),
        )
        payslip = compute_payslip(
            PayrollInput(
                staff_id="staff-1",
                month="2026-06",
                hourly_wage=10_000,
                rate_set_ref=self.RATES.effective_from,
                worked_shifts=(shift,),
                regular_headcount=3,
            ),
            self.RATES,
        )
        assert payslip.items[PayItem.BASE] == 40_000, (
            "계획 없이 일한 4시간이 전액 지급된다 — 따라서 '급여 영향 없음' 라벨은 거짓이다"
        )
