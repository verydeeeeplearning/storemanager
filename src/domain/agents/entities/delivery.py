"""알림 시도의 불변 기록입니다. 대기·게시·실제 도달을 증거에 따라 구분합니다.

원장은 append-only입니다. 발송 처분과 실제 시도 결과는 별도로 남깁니다.
오래된 status만으로 도달을 추정하지 않고 전달 단계와 영수증 참조를 함께 읽습니다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from src.domain.agents.errors import IncoherentDeliveryError, InvalidLedgerEntryError
from src.domain.agents.value_objects.enums import DeliveryStatus
from src.domain.agents.value_objects.ids import CaseId, StoreId
from src.domain.value_objects.delivery_stage import DeliveryStage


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

    delivery_stage: DeliveryStage | None = None
    """관측한 전달 단계. 옛 기록이나 증거가 없는 시도는 None입니다."""
    receipt_ref: str | None = None
    retry_at: datetime | None = None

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
