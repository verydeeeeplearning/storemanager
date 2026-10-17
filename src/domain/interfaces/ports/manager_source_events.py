"""원천 사건 영수증 inbox 의 포트 (PLAN68 K07).

인간 finance 입력 또는 직원 회신과 같은 commit 에 남은 영수증을 claim 하고 원천 행과 대조한다.
native 원천 소비 단계가 이 포트를 쓴다. 옛 K07 대상 조회, 사건 기록, 자료 대기 전환 포트는
PLAN70 8.4에서 지웠다.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from src.domain.entities.source_event_receipt import SourceEventReceipt


class SourceReceiptInboxPort(Protocol):
    def claim_due(
        self,
        tenant_id: str,
        *,
        owner: str,
        lease_seconds: int,
        limit: int,
        max_attempts: int,
    ) -> list[SourceEventReceipt]:
        """처리할 영수증을 claim 한다. 시도를 다 쓴 영수증은 격리된 상태로 돌려준다."""
        ...

    def source_mismatch(self, receipt: SourceEventReceipt) -> str | None:
        """현재 원천 행과 대조한다. 맞으면 None, 아니면 격리 사유 코드를 돌려준다."""
        ...

    def complete(self, receipt: SourceEventReceipt, *, owner: str, outcome: str) -> None: ...

    def defer(
        self, receipt: SourceEventReceipt, *, owner: str, retry_seconds: int, reason_code: str
    ) -> None: ...

    def quarantine(self, receipt: SourceEventReceipt, *, error_code: str) -> None: ...
