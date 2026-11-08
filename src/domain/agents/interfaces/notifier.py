"""알림 채널 포트.

알림은 **케이스에 귀속된다**(설계서 3-3). `thread_id = case_id`이므로,
사장님이 알림에 답하면 그 케이스의 대화 스레드로 이어진다.
그래서 채널이 무엇이든 `case_id`를 함께 받는다.
"""

from __future__ import annotations

from typing import Protocol

from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.value_objects.ids import CaseId, StoreId
from src.domain.value_objects.driver_data import DeliveryResult


class NotifierPort(Protocol):
    """검토를 통과한 신호를 사장님에게 전달한다."""

    def send(
        self, store_id: StoreId, case_id: CaseId, candidate: JudgmentCandidate
    ) -> DeliveryResult: ...
