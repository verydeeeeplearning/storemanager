"""하루 1회 마감 점검 use case 의 두 포트를 메모리로 구현한 시험용 대역 (PLAN_70 Phase 3 D-03).

실제 PG 구현(`PostgresDeadlineCandidates`, `PostgresDeadlineAlertLog`)과 같은 약속을 지킨다:
같은 매장, 같은 공고, 같은 기준일의 알림은 한 번만 기록한다. 이 대역은 약속의 모양만 같고 RLS 와
트랜잭션은 없으므로, 격리와 동시성은 PG 시험(`test_grant_deadline_sweep_pg.py`)이 확인한다.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from src.application.use_cases.notify_deadline import (
    AlertOutcome,
    DeadlineAlert,
    DeadlineCandidate,
)


class InMemoryDeadlineStore:
    def __init__(self, candidates: Sequence[DeadlineCandidate] = ()) -> None:
        self._candidates = tuple(candidates)
        self.alerts: list[DeadlineAlert] = []
        self.swept: set[tuple[str, date]] = set()

    def candidates(self, tenant_id: str, *, today: date) -> Sequence[DeadlineCandidate]:
        return self._candidates

    def sweep_done(self, tenant_id: str, *, sweep_date: date) -> bool:
        return (tenant_id, sweep_date) in self.swept

    def deliver_once(self, tenant_id: str, alert: DeadlineAlert) -> AlertOutcome:
        key = (alert.store_id, alert.grant_id, alert.alert_date)
        if any((a.store_id, a.grant_id, a.alert_date) == key for a in self.alerts):
            return AlertOutcome(recorded=False, recipients=0)
        self.alerts.append(alert)
        return AlertOutcome(recorded=True, recipients=1)

    def mark_sweep_done(self, tenant_id: str, *, sweep_date: date, alerts: int) -> None:
        self.swept.add((tenant_id, sweep_date))
