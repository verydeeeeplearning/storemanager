"""노무/급여 도메인 엔티티 — PLAN_36 LAB-01 §7.1.

세무(MON-01)와 형제 패턴: AI는 **계산/초안**만, 제출/판단은 노무사 아웃소싱.
법정값은 services/labor_payroll.LaborRateSet(RULE-DATA, 버전)로 주입 — 엔티티는 보유만.
naive datetime 주입(now() 금지), frozen + __post_init__ 불변식.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from ..errors import InvalidValue
from .attendance import AttendanceLedger
from .shift import Shift


class PayItem(StrEnum):
    """급여 구성 항목."""

    BASE = "base"  # 기본급(소정근로)
    WEEKLY_HOLIDAY = "weekly_holiday"  # 주휴수당(제55조)
    OVERTIME = "overtime"  # 연장 가산(제56조 ×0.5 추가)
    NIGHT = "night"  # 야간 가산(22-06 ×0.5 추가)
    HOLIDAY = "holiday"  # 휴일 가산


@dataclass(frozen=True)
class PayrollInput:
    """급여 계산 입력 DTO. ledger=출퇴근 기록부(PEO-02), worked_shifts=시간상세(가산 산정)."""

    staff_id: str
    month: str  # "YYYY-MM"
    hourly_wage: int
    rate_set_ref: str  # 적용 LaborRateSet 버전(effective_from) — 재현성
    worked_shifts: tuple[Shift, ...] = ()
    ledger: AttendanceLedger | None = None

    def __post_init__(self) -> None:
        if self.hourly_wage <= 0:
            raise InvalidValue(f"시급은 양수여야 함: {self.hourly_wage}")
        if not self.rate_set_ref.strip():
            raise InvalidValue("rate_set_ref(법정값 버전) 필수 — 재현성")


@dataclass(frozen=True)
class Payslip:
    """급여명세서(초안). 결정론 계산 산출, rule_ref 면책."""

    staff_id: str
    month: str
    items: Mapping[PayItem, int] = field(default_factory=dict)
    deductions: Mapping[str, int] = field(default_factory=dict)
    gross: int = 0
    net: int = 0
    rule_ref: str = ""

    def __post_init__(self) -> None:
        if self.gross < 0 or self.net < 0:
            raise InvalidValue("급여 음수 불가")
        expected_net = self.gross - sum(self.deductions.values())
        if self.net != expected_net:
            raise InvalidValue(
                f"net 불일치: net={self.net} != gross-공제={expected_net}"
            )


@dataclass(frozen=True)
class LaborFilingDraft:
    """신고서 초안. ⚠️ status는 'draft' 고정 — 자동 제출 금지(R4). 제출은 노무사 핸드오프."""

    kind: str
    payload_ref: str
    status: str = "draft"

    def __post_init__(self) -> None:
        if not self.kind.strip():
            raise InvalidValue("신고서 종류(kind) 필수")
        if self.status != "draft":
            raise InvalidValue(
                f"LaborFilingDraft는 draft만 허용(자동제출 금지): {self.status}"
            )


@dataclass(frozen=True)
class LaborerHandoff:
    """노무사 아웃소싱 위임 요청 — 자격 필요 행위(신고 제출·분쟁·판단)."""

    action: str  # 예: "filing_submit", "dispute", "worker_status_judgment"
    reason: str
    payload_ref: str = ""

    def __post_init__(self) -> None:
        if not self.action.strip() or not self.reason.strip():
            raise InvalidValue("핸드오프에 action·reason 필수")
