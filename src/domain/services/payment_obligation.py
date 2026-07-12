"""선제 지급의무 예측 — LAB-01 §9-4. 주간 isocalendar 버킷 + 개근 게이트. LLM 없음, 추정 없음.

주휴수당(제55조) 지급의무는 주 소정 15h↑ ∧ 개근 시 발생한다. 아직 발생 전인 주를 사전 예측해
선제 알림한다. 15h 임계는 labor_payroll.LaborRateSet.weekly_holiday_threshold_hours를 재사용한다
(호출측이 threshold_hours로 주입, 중복 정의 금지). lead_days는 seam(팀 확정 대기 → 기본값 DRAFT).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from datetime import date

from ..entities.payment_obligation import ObligationKind, PaymentObligationForecast
from ..entities.shift import Shift

# ⚠️DRAFT seam — 선제 알림 리드타임(일). 팀이 lead/의무범위 확정 시 대체(draft_gated).
DEFAULT_LEAD_DAYS = 2


def forecast_payment_obligations(
    *,
    staff_id: str,
    worked_shifts: Sequence[Shift],
    threshold_hours: float,
    absent_weeks: frozenset[tuple[int, int]] = frozenset(),
    kind: ObligationKind = ObligationKind.WEEKLY_HOLIDAY,
    lead_days: int = DEFAULT_LEAD_DAYS,
) -> tuple[PaymentObligationForecast, ...]:
    """주간 버킷별 예상 소정근로가 임계 이상이고 개근인 주에 대해 지급의무 예측을 생성한다.

    absent_weeks((iso_year, iso_week)에 결근 존재)는 개근 미충족 → 억제(예측 안 함).
    """
    weekly: dict[tuple[int, int], float] = defaultdict(float)
    for shift in worked_shifts:
        iso = shift.start_at.isocalendar()
        weekly[(iso[0], iso[1])] += shift.worked_hours

    forecasts: list[PaymentObligationForecast] = []
    for (iso_year, iso_week), hours in sorted(weekly.items()):
        if (iso_year, iso_week) in absent_weeks:
            continue  # 개근 미충족 → 주휴 지급의무 없음
        if hours < threshold_hours:
            continue
        due_date = date.fromisocalendar(iso_year, iso_week, 7)  # ISO 주 종료(일요일)
        forecasts.append(
            PaymentObligationForecast(
                staff_id=staff_id,
                iso_year=iso_year,
                iso_week=iso_week,
                kind=kind,
                projected_hours=round(hours, 6),
                threshold_hours=threshold_hours,
                due_date=due_date,
                lead_days=lead_days,
                reason=f"주 소정 {round(hours, 6)}h ≥ {threshold_hours}h ∧ 개근",
            )
        )
    return tuple(forecasts)
