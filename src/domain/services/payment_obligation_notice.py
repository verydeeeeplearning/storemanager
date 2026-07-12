"""선제 지급의무 알림 메시지 빌더 — 결정론, 순수 (LAB-01 §9-4).

attendance_notice와 동일 패턴: use case는 발송만, 메시지 형상은 여기서 결정론으로 만든다.
"""

from __future__ import annotations

from ..entities.payment_obligation import PaymentObligationForecast

_KIND_LABEL = {"weekly_holiday": "주휴수당"}


def build_payment_obligation_message(
    forecast: PaymentObligationForecast,
    *,
    staff_name: str | None = None,
    link: str = "",
) -> dict[str, object]:
    """지급의무 예측 → 점주 선제 알림 메시지(결정론)."""
    who = staff_name or forecast.staff_id
    label = _KIND_LABEL.get(forecast.kind.value, forecast.kind.value)
    text = (
        f"{who} — {forecast.iso_year}년 {forecast.iso_week}주차 소정근로 "
        f"{forecast.projected_hours}h로 {label} 지급의무가 곧 발생합니다"
        f"(예정일 {forecast.due_date.isoformat()})."
    )
    return {
        "type": "payment_obligation",
        "kind": forecast.kind.value,
        "staff_id": forecast.staff_id,
        "iso_year": forecast.iso_year,
        "iso_week": forecast.iso_week,
        "projected_hours": forecast.projected_hours,
        "due_date": forecast.due_date.isoformat(),
        "text": text,
        "link": link,
    }
