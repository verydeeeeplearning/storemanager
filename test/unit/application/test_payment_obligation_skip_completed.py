"""선제 지급의무 알림 완료-스킵 멱등 — 완료 확정 시만 스킵, 상태 미상은 억제 금지 (LAB-01 §9-4).

멱등키=(staff_id, iso_week, obligation_kind). 이미 *완료 확정*(status=completed/notified/paid)된
주만 건너뛴다. 상태 미상/부재는 스킵하지 않는다(법정 의무 알림을 모호한 상태로 누락 금지).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from src.application.use_cases.notify_payment_obligation import (
    notify_payment_obligations,
    obligation_idem_key,
)
from src.domain.entities.payment_obligation import ObligationKind, PaymentObligationForecast
from src.domain.entities.shift import Shift
from src.domain.interfaces.ports import Row, TenantScope
from src.infrastructure.drivers.notify import InAppNotifyDriver


@dataclass(frozen=True)
class _Scope:
    tenant_id: str = "t"

    def apply(self, conn: Any) -> None:
        return None


class _Repo:
    def __init__(self, rows_by_key: dict[str, list[Row]]) -> None:
        self._rows_by_key = rows_by_key
        self.inserted: list[Row] = []

    def query(self, entity: str, filter: Row, scope: TenantScope) -> list[Row]:
        return list(self._rows_by_key.get(str(filter.get("idempotency_key")), []))

    def insert(self, entity: str, row: Row, scope: TenantScope) -> Row:
        self.inserted.append({"_entity": entity, **row})
        return row


def _shift() -> Shift:
    return Shift(
        shift_id="s",
        staff_id="staff-1",
        start_at=datetime(2026, 6, 22, 9, 0),
        end_at=datetime(2026, 6, 23, 0, 0),  # 15.0h
    )


def _key() -> str:
    iso = _shift().start_at.isocalendar()
    forecast = PaymentObligationForecast(
        staff_id="staff-1",
        iso_year=iso[0],
        iso_week=iso[1],
        kind=ObligationKind.WEEKLY_HOLIDAY,
        projected_hours=15.0,
        threshold_hours=15.0,
        due_date=_shift().start_at.date(),
        lead_days=2,
    )
    return obligation_idem_key(forecast)


def _run(repo: _Repo, sent: list) -> tuple:
    notifier = InAppNotifyDriver(deliver=lambda t, m, c: sent.append(t))
    return notify_payment_obligations(
        staff_id="staff-1",
        worked_shifts=[_shift()],
        threshold_hours=15.0,
        targets=({"id": "owner"},),
        notifier=notifier,
        repo=repo,
        scope=_Scope(),
    )


def test_skips_when_completed():
    sent: list = []
    repo = _Repo({_key(): [{"idempotency_key": _key(), "status": "completed"}]})
    results = _run(repo, sent)
    assert results == ()
    assert sent == []  # 완료 확정 → 스킵


def test_does_not_skip_when_status_unknown():
    sent: list = []
    repo = _Repo({_key(): [{"idempotency_key": _key(), "status": "pending"}]})
    results = _run(repo, sent)
    assert len(results) == 1  # 상태 미상(pending) → 억제 금지, 발송
    assert sent == [{"id": "owner"}]


def test_does_not_skip_when_no_record():
    sent: list = []
    repo = _Repo({})
    results = _run(repo, sent)
    assert len(results) == 1  # 기록 없음 → 발송
