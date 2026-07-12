"""선제 지급의무 알림 use case — forecast→builder→NotifyPort.send (LAB-01 §9-4).

직원 근무 누적을 예측해 '곧 주휴 지급의무 발생'을 점주·대표에게 선제 통지한다. 결정적 순서.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from src.application.use_cases.notify_payment_obligation import notify_payment_obligations
from src.domain.entities.shift import Shift
from src.domain.interfaces.ports import Row, TenantScope
from src.infrastructure.drivers.notify import InAppNotifyDriver


@dataclass(frozen=True)
class _Scope:
    tenant_id: str = "t"

    def apply(self, conn: Any) -> None:
        return None


class _Repo:
    """완료 기록 없음 — 항상 미완료(스킵 안 함)."""

    def __init__(self) -> None:
        self.inserted: list[Row] = []

    def query(self, entity: str, filter: Row, scope: TenantScope) -> list[Row]:
        return []

    def insert(self, entity: str, row: Row, scope: TenantScope) -> Row:
        self.inserted.append({"_entity": entity, **row})
        return row


def _shift() -> Shift:
    # 09:00-익일 00:00 = 15.0h ≥ 15h → 지급의무 예측 1건
    return Shift(
        shift_id="s",
        staff_id="staff-1",
        start_at=datetime(2026, 6, 22, 9, 0),
        end_at=datetime(2026, 6, 23, 0, 0),
    )


def test_notify_sends_obligation_to_owner_and_manager():
    sent: list = []
    repo = _Repo()
    notifier = InAppNotifyDriver(deliver=lambda t, m, c: sent.append((t, m)))
    results = notify_payment_obligations(
        staff_id="staff-1",
        worked_shifts=[_shift()],
        threshold_hours=15.0,
        targets=({"id": "owner"}, {"id": "mgr"}),
        notifier=notifier,
        repo=repo,
        scope=_Scope(),
        staff_name="이알바",
    )
    assert len(results) == 2
    assert all(r.status == "delivered" for r in results)
    assert {t["id"] for t, _m in sent} == {"owner", "mgr"}
    assert all(m["type"] == "payment_obligation" for _t, m in sent)
    assert all("이알바" in m["text"] for _t, m in sent)
    assert len(repo.inserted) == 1
    assert repo.inserted[0]["status"] == "notified"


def test_notify_deterministic_order_by_target_id():
    sent: list = []
    notifier = InAppNotifyDriver(deliver=lambda t, m, c: sent.append(t["id"]))
    notify_payment_obligations(
        staff_id="staff-1",
        worked_shifts=[_shift()],
        threshold_hours=15.0,
        targets=({"id": "mgr"}, {"id": "owner"}, {"id": "admin"}),
        notifier=notifier,
        repo=_Repo(),
        scope=_Scope(),
    )
    assert sent == ["admin", "mgr", "owner"]


def test_no_notify_when_below_threshold():
    sent: list = []
    notifier = InAppNotifyDriver(deliver=lambda t, m, c: sent.append(t))
    short = Shift(
        shift_id="s",
        staff_id="staff-1",
        start_at=datetime(2026, 6, 22, 9, 0),
        end_at=datetime(2026, 6, 22, 14, 0),  # 5h < 15h
    )
    results = notify_payment_obligations(
        staff_id="staff-1",
        worked_shifts=[short],
        threshold_hours=15.0,
        targets=({"id": "owner"},),
        notifier=notifier,
        repo=_Repo(),
        scope=_Scope(),
    )
    assert results == ()
    assert sent == []
