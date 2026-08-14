"""배송 레코드 — 알림이 실제로 채널에 닿았는지의 불변 기록.

원장은 append-only다. 처분(`Disposition`)이 "보내기로 정했다"라면, 배송 레코드는
"실제로 닿았다/못 닿았다"다. pass 처분을 원장에 쓴 뒤 발송이 실패하면, 그 실패가
FAILED 배송 레코드로 append된다 — 그러면 케이스의 실효 상태는 더 이상 pass가 아니다.

이 분리가 "보냈다고 원장에 쓰고 실제로는 안 갔다"는 조용한 실패를 막는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from src.domain.agents.errors import IncoherentDeliveryError, InvalidLedgerEntryError
from src.domain.agents.value_objects.enums import DeliveryStatus
from src.domain.agents.value_objects.ids import CaseId, StoreId


@dataclass(frozen=True, slots=True)
class DeliveryRecord:
    """알림 발송 시도 한 건의 불변 기록."""

    store_id: StoreId
    case_id: CaseId
    channel: str
    """어느 채널로 보냈나 (console/file/…). 채널별 도달률을 나중에 본다."""

    status: DeliveryStatus
    attempted_at: datetime

    detail: str | None = None
    """FAILED일 때 실패 사유. DELIVERED일 때는 선택(영수증 등)."""

    def __post_init__(self) -> None:
        if self.attempted_at.tzinfo is None:
            msg = (
                f"attempted_at에 timezone이 없습니다: {self.attempted_at!r}. "
                "원장은 시간순 집계의 근거이므로 naive datetime을 받지 않습니다."
            )
            raise InvalidLedgerEntryError(msg)
        if not self.channel.strip():
            msg = "channel이 비었습니다. 어느 채널로 보냈는지 없으면 도달률을 집계할 수 없습니다."
            raise InvalidLedgerEntryError(msg)
        if self.status is DeliveryStatus.FAILED and not (self.detail and self.detail.strip()):
            msg = (
                "FAILED 배송에는 실패 사유(detail)가 있어야 합니다. "
                "없으면 '왜 안 닿았나'를 답할 수 없습니다."
            )
            raise IncoherentDeliveryError(msg)
