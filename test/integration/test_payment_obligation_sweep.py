"""선제 지급의무 cron 스윕 — 다주 예측·완료 스킵·opt-out 존중 (LAB-01 §9-4, PLAN_36).

여러 주에 걸친 근무를 예측해, 완료 확정된 주는 스킵하고 나머지 주만 점주에게 선제 통지한다.
opt-out 수신자는 건너뛴다(skipped_opt_out). in-memory 포트로 전체 루프를 검증한다(DB 불요).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

import pytest
from src.application.use_cases.notify_payment_obligation import (
    notify_payment_obligations,
    obligation_idem_key,
)
from src.domain.entities.payment_obligation import ObligationKind, PaymentObligationForecast
from src.domain.entities.shift import Shift
from src.domain.interfaces.ports import Row, TenantScope
from src.infrastructure.drivers.notify import InAppNotifyDriver

pytestmark = [pytest.mark.integration]


@dataclass(frozen=True)
class _Scope:
    tenant_id: str = "t"

    def apply(self, conn: Any) -> None:
        return None


class _Repo:
    def __init__(self, completed_keys: set[str]) -> None:
        self._completed = completed_keys
        self.inserted: list[Row] = []

    def query(self, entity: str, filter: Row, scope: TenantScope) -> list[Row]:
        key = str(filter.get("idempotency_key"))
        if key in self._completed:
            return [{"idempotency_key": key, "status": "completed"}]
        return []

    def insert(self, entity: str, row: Row, scope: TenantScope) -> Row:
        self.inserted.append({"_entity": entity, **row})
        return row


def _week_shift(month: int, day: int) -> Shift:
    # 09:00-익일 00:00 = 15.0h ≥ 15h
    return Shift(
        shift_id=f"s-{month}-{day}",
        staff_id="staff-1",
        start_at=datetime(2026, month, day, 9, 0),
        end_at=datetime(2026, month, day + 1, 0, 0),
    )


def _key_for(shift: Shift) -> str:
    iso = shift.start_at.isocalendar()
    return obligation_idem_key(
        PaymentObligationForecast(
            staff_id="staff-1",
            iso_year=iso[0],
            iso_week=iso[1],
            kind=ObligationKind.WEEKLY_HOLIDAY,
            projected_hours=15.0,
            threshold_hours=15.0,
            due_date=shift.start_at.date(),
            lead_days=2,
        )
    )


def test_sweep_notifies_uncompleted_weeks_and_respects_optout():
    week_a = _week_shift(6, 15)  # 완료 처리할 주
    week_b = _week_shift(6, 22)  # 미완료 주(통지 대상)

    sent: list = []
    notifier = InAppNotifyDriver(
        deliver=lambda t, m, c: sent.append((t["id"], m["iso_week"])),
        opt_out={"mgr"},
    )
    results = notify_payment_obligations(
        staff_id="staff-1",
        worked_shifts=[week_a, week_b],
        threshold_hours=15.0,
        targets=({"id": "owner"}, {"id": "mgr"}),
        notifier=notifier,
        repo=_Repo(completed_keys={_key_for(week_a)}),
        scope=_Scope(),
        staff_name="이알바",
    )

    # 완료된 week_a는 스킵 → week_b만 통지(owner delivered, mgr opt-out).
    assert {r.target_id for r in results} == {"owner", "mgr"}
    delivered = [r for r in results if r.status == "delivered"]
    skipped = [r for r in results if r.status == "skipped_opt_out"]
    assert [r.target_id for r in delivered] == ["owner"]
    assert [r.target_id for r in skipped] == ["mgr"]
    # 실제 전달된 것은 week_b 뿐(mgr는 opt-out이라 deliver 미호출).
    assert sent == [("owner", week_b.start_at.isocalendar()[1])]
