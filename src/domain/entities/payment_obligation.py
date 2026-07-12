"""선제 지급의무 예측 DTO — LAB-01 §9-4. payroll.py와 분리(사후계산 ↔ 사전예측 충돌 회피).

사후 급여계산(labor_payroll)과 달리, 아직 발생하지 않은 지급의무(예: 곧 주휴 15h 도달)를
*사전* 예측해 점주에게 선제 알림한다. 결정론 산출, frozen. naive date 주입(now() 금지).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from ..errors import InvalidValue


class ObligationKind(StrEnum):
    """지급의무 종류 — 현재 주휴수당(제55조)만. 연장/휴일 등은 확장 여지."""

    WEEKLY_HOLIDAY = "weekly_holiday"  # 주휴수당 지급의무(주 15h↑ ∧ 개근)


@dataclass(frozen=True)
class PaymentObligationForecast:
    """한 직원·한 주(iso week)에 대한 지급의무 발생 예측 1건.

    projected_hours=해당 주 예상 소정근로, due_date=지급의무 확정 예정일(ISO주 종료),
    lead_days=사전 알림 리드타임(seam, 팀 확정 대기). 개근 미충족 주는 예측하지 않는다.
    """

    staff_id: str
    iso_year: int
    iso_week: int
    kind: ObligationKind
    projected_hours: float
    threshold_hours: float
    due_date: date
    lead_days: int
    reason: str = ""

    def __post_init__(self) -> None:
        if not self.staff_id.strip():
            raise InvalidValue("PaymentObligationForecast에 staff_id 필수")
        if self.projected_hours < 0 or self.threshold_hours < 0:
            raise InvalidValue("예상/임계 근로시간 음수 불가")
        if self.lead_days < 0:
            raise InvalidValue(f"lead_days 음수 불가: {self.lead_days}")
