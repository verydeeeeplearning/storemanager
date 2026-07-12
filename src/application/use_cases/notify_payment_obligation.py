"""선제 지급의무 알림 use case — forecast → builder → NotifyPort.send (LAB-01 §9-4).

Clean Arch: 포트(NotifyPort·StateRepository)·도메인(payment_obligation) 에만 의존. cron 스윕이
직원 근무 누적을 예측해 '곧 주휴 지급의무 발생'을 점주에게 선제 통지한다. 완료-스킵 멱등:
(staff_id, iso_week, obligation_kind) 키로 이미 *완료 확정*된 알림만 건너뛴다 —
상태 미상은 억제하지 않는다(법정 의무 알림을 모호한 상태로 누락 금지).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from uuid import uuid4

from src.domain.entities.payment_obligation import PaymentObligationForecast
from src.domain.entities.shift import Shift
from src.domain.interfaces.ports import (
    DeliveryResult,
    NotifyPort,
    Row,
    StateRepository,
    TenantScope,
)
from src.domain.services.payment_obligation import (
    DEFAULT_LEAD_DAYS,
    forecast_payment_obligations,
)
from src.domain.services.payment_obligation_notice import build_payment_obligation_message

# 완료 확정으로 간주하는 상태값 — 이 상태의 기록이 있을 때만 스킵한다(상태 미상은 스킵 금지).
_COMPLETED_STATUSES = frozenset({"completed", "notified", "paid"})


def obligation_idem_key(forecast: PaymentObligationForecast) -> str:
    """완료-스킵 멱등키 = (staff_id, iso_week, obligation_kind)."""
    return f"{forecast.staff_id}:{forecast.iso_year}-W{forecast.iso_week:02d}:{forecast.kind.value}"


def _target_id(target: Any) -> str:
    if isinstance(target, Mapping):
        return str(target.get("id") or target.get("user_id") or "")
    return str(getattr(target, "id", target))


def _is_completed(rows: Sequence[Row]) -> bool:
    """완료 확정 여부 — 상태값이 명시적 완료일 때만 True. 상태 미상/부재는 False(스킵 안 함)."""
    return any(str(row.get("status")) in _COMPLETED_STATUSES for row in rows)


def _completion_row(
    forecast: PaymentObligationForecast,
    key: str,
    deliveries: Sequence[DeliveryResult],
    tenant_id: str,
) -> Row:
    return {
        "id": str(uuid4()),
        "tenant_id": tenant_id,
        "staff_id": forecast.staff_id,
        "iso_year": forecast.iso_year,
        "iso_week": forecast.iso_week,
        "obligation_kind": forecast.kind.value,
        "idempotency_key": key,
        "status": "notified",
        "delivery_results": [
            {
                "status": item.status,
                "channel": item.channel,
                "target_id": item.target_id,
                "detail": item.detail,
            }
            for item in deliveries
        ],
    }


def notify_payment_obligations(
    *,
    staff_id: str,
    worked_shifts: Sequence[Shift],
    threshold_hours: float,
    targets: Sequence[Any],
    notifier: NotifyPort,
    repo: StateRepository,
    scope: TenantScope,
    absent_weeks: frozenset[tuple[int, int]] = frozenset(),
    staff_name: str | None = None,
    link: str = "",
    channel: str = "app",
    lead_days: int = DEFAULT_LEAD_DAYS,
    completed_entity: str = "payment_obligations",
) -> tuple[DeliveryResult, ...]:
    """예측 → 완료-스킵 → 메시지 빌드 → 점주 통지. 수신자 id 정렬(결정적 순서)."""
    forecasts = forecast_payment_obligations(
        staff_id=staff_id,
        worked_shifts=worked_shifts,
        threshold_hours=threshold_hours,
        absent_weeks=absent_weeks,
        lead_days=lead_days,
    )
    ordered = sorted(targets, key=_target_id)
    results: list[DeliveryResult] = []
    for forecast in forecasts:
        key = obligation_idem_key(forecast)
        rows = repo.query(completed_entity, {"idempotency_key": key}, scope)
        if _is_completed(rows):
            continue  # 완료 확정된 주만 스킵(멱등)
        message = build_payment_obligation_message(forecast, staff_name=staff_name, link=link)
        deliveries = tuple(notifier.send(target, message, channel) for target in ordered)
        results.extend(deliveries)
        accepted = {"delivered", "queued", "skipped_opt_out"}
        if deliveries and all(item.status in accepted for item in deliveries):
            repo.insert(
                completed_entity,
                _completion_row(forecast, key, deliveries, scope.tenant_id),
                scope,
            )
    return tuple(results)
