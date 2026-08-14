"""원장 포트.

원장은 append-only다. 수정·삭제 메서드를 의도적으로 두지 않는다 —
인터페이스에 없으면 구현체가 생겨도 호출할 곳이 없다.
"""

from __future__ import annotations

from typing import Protocol

from src.domain.agents.entities.delivery import DeliveryRecord
from src.domain.agents.entities.ledger import LedgerEntry
from src.domain.agents.value_objects.ids import CaseId, StoreId


class LedgerPort(Protocol):
    """케이스 원장 기록."""

    def record(self, entry: LedgerEntry) -> None:
        """처분 한 건을 추가한다. 기존 기록은 건드리지 않는다."""
        ...

    def record_delivery(self, record: DeliveryRecord) -> None:
        """발송 시도 결과 한 건을 추가한다.

        처분 기록과 같은 원장에 append되지만 별개의 레코드다. pass 처분 뒤에
        FAILED 배송이 append되면 케이스의 실효 상태는 더 이상 pass가 아니다.
        """
        ...


class CaseIdFactory(Protocol):
    """새 케이스 식별자 발급.

    `thread_id = case_id`(설계서 8.1)이므로 발급된 ID는 대화 스레드 키가 된다.
    한 번 쓰인 ID가 재사용되면 서로 다른 사안의 대화가 섞인다.
    """

    def next_case_id(self, store_id: StoreId) -> CaseId: ...
