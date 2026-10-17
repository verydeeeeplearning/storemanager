"""Port of the demand allocation ledger (PLAN71 R3, RT-02, REV-05/06).

수요를 열고, 공급 예정량을 연결하고, 도착과 취소를 기록하는 곳이다. 합계 규칙은 도메인
(`demand_allocation`)이 정하고, 구현은 같은 수요를 동시에 건드리는 호출을 잠금 아래에서 직렬화한다.
모든 호출은 서버가 검증한 운영 run 문맥에서만 이루어지며, 매장과 접수자는 문맥이 정한다.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.demand_allocation import (
        AllocationDecision,
        AllocationUpdate,
        Demand,
        DemandKind,
    )
    from src.domain.interfaces.ports.sense import RunContext


class DemandLedgerPort(Protocol):
    def open_demand(  # noqa: PLR0913
        self,
        context: RunContext,
        *,
        kind: DemandKind,
        subject: str,
        source_ref: str,
        needed_from: datetime,
        needed_until: datetime,
        quantity: Decimal,
        allowed_surplus: Decimal = ...,
    ) -> Demand:
        """Open the demand named by `source_ref`, or return the one already opened for it.

        The same reference with other content is a contract conflict.
        """
        ...

    def read(self, context: RunContext, demand_id: str) -> Demand | None:
        """The demand and all of its allocations, or None when this store has no such demand."""
        ...

    def allocate(
        self,
        context: RunContext,
        demand_id: str,
        *,
        source_ref: str,
        quantity: Decimal,
        available_at: datetime,
    ) -> AllocationDecision:
        """Attach a planned supply, or return why not (over-allocated, too late, conflict)."""
        ...

    def confirm(self, context: RunContext, demand_id: str, allocation_id: str) -> AllocationUpdate:
        """The supplier or the person accepted. The occupied quantity does not change."""
        ...

    def receive(
        self, context: RunContext, demand_id: str, allocation_id: str, quantity: Decimal
    ) -> AllocationUpdate:
        """Record what actually arrived. A late or excess part is reported as surplus."""
        ...

    def release(
        self,
        context: RunContext,
        demand_id: str,
        allocation_id: str,
        quantity: Decimal | None = ...,
    ) -> AllocationUpdate:
        """Release the part that has not arrived (all of it when no quantity is given)."""
        ...
