"""알림 발송 유스케이스.

`emit_signal` 툴이 게이트를 통과한 뒤 이 유스케이스를 부른다. 하는 일은 둘이다 —
채널로 보내고, **보낸 결과를 원장에 남긴다.**

두 번째가 핵심이다. 처분(pass)만 원장에 있고 발송 결과가 없으면, 발송이 실패했을 때
"보냈다고 원장에 썼는데 실제로는 안 갔다"는 조용한 실패가 된다. 그래서 성공이든
실패든 배송 레코드를 append한다. 원장은 append-only이므로 이 레코드가 pass 뒤에
붙으면 케이스의 실효 상태가 갱신된다.
"""

from __future__ import annotations

from src.domain.agents.entities.delivery import DeliveryRecord
from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.interfaces.clock import ClockPort
from src.domain.agents.interfaces.ledger import LedgerPort
from src.domain.agents.interfaces.notifier import NotifierPort
from src.domain.agents.value_objects.enums import DeliveryStatus
from src.domain.agents.value_objects.ids import CaseId, StoreId


class EmitSignalUseCase:
    """검토를 통과한 신호를 채널로 보내고 배송 결과를 원장에 남긴다."""

    def __init__(
        self,
        *,
        notifier: NotifierPort,
        ledger: LedgerPort,
        clock: ClockPort,
        channel: str = "console",
    ) -> None:
        self._notifier = notifier
        self._ledger = ledger
        self._clock = clock
        self._channel = channel

    def execute(
        self, store_id: StoreId, case_id: CaseId, candidate: JudgmentCandidate
    ) -> DeliveryRecord:
        """발송을 시도하고 그 결과를 배송 레코드로 남긴 뒤 돌려준다."""
        try:
            self._notifier.send(store_id, case_id, candidate)
        except Exception as exc:  # noqa: BLE001
            # 발송 실패는 종류를 가리지 않고 전부 원장에 남긴다. 어떤 예외든 조용히
            # 지나가면 "안 갔는데 원장은 pass"가 된다 — 이 시스템이 가장 피하는 상태다.
            return self._record(
                store_id,
                case_id,
                DeliveryStatus.FAILED,
                detail=f"{type(exc).__name__}: {exc}",
            )
        return self._record(store_id, case_id, DeliveryStatus.DELIVERED)

    def _record(
        self,
        store_id: StoreId,
        case_id: CaseId,
        status: DeliveryStatus,
        *,
        detail: str | None = None,
    ) -> DeliveryRecord:
        record = DeliveryRecord(
            store_id=store_id,
            case_id=case_id,
            channel=self._channel,
            status=status,
            attempted_at=self._clock.now(),
            detail=detail,
        )
        self._ledger.record_delivery(record)
        return record
