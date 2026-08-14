"""집행 포트.

집행은 매장을 대신해 바깥으로 나가는 행동이다(게시·직원 메시지 등). 알림(notifier)이
사장님에게 알리는 것이라면, 집행은 사장님을 대신해 실제로 무언가를 하는 것이라
사람 승인 경계(HITL)가 필요하다. 무엇을 실제로 하는지는 어댑터가 안다.
"""

from __future__ import annotations

from typing import Protocol

from src.domain.agents.value_objects.ids import StoreId


class ExecutorPort(Protocol):
    """승인된 집행을 실제로 수행하고 영수증(결과 요약)을 돌려준다."""

    def execute(self, store_id: StoreId, action: str, detail: str) -> str: ...
