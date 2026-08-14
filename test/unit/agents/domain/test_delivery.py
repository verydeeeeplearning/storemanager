"""배송 레코드 — 알림이 실제로 채널에 닿았는지의 불변 기록.

처분(Disposition)이 "보내기로 정했다"라면, 배송 레코드는 "실제로 닿았다/못 닿았다"다.
설계상 원장은 append-only이므로, pass 처분 뒤에 배송 실패가 append되면
케이스의 실효 상태는 pass가 아니게 된다(Test 5.4).
"""

from datetime import UTC, datetime

import pytest
from src.domain.agents.entities.delivery import DeliveryRecord
from src.domain.agents.errors import IncoherentDeliveryError, InvalidLedgerEntryError
from src.domain.agents.value_objects.enums import DeliveryStatus
from src.domain.agents.value_objects.ids import CaseId, StoreId

NOW = datetime(2026, 8, 9, 12, 0, tzinfo=UTC)
STORE = StoreId("store-001")
CASE = CaseId("case-0001")


def delivered(**overrides: object) -> DeliveryRecord:
    defaults: dict[str, object] = {
        "store_id": STORE,
        "case_id": CASE,
        "channel": "console",
        "status": DeliveryStatus.DELIVERED,
        "attempted_at": NOW,
    }
    return DeliveryRecord(**{**defaults, **overrides})  # type: ignore[arg-type]


class TestDeliveredRecord:
    def test_delivered_needs_no_detail(self) -> None:
        assert delivered().detail is None

    def test_delivered_carries_its_channel(self) -> None:
        assert delivered(channel="file").channel == "file"


class TestFailedRecord:
    def test_failure_must_carry_a_reason(self) -> None:
        # 실패 사유가 없으면 "왜 안 닿았나"를 원장에서 답할 수 없다.
        with pytest.raises(IncoherentDeliveryError):
            delivered(status=DeliveryStatus.FAILED, detail=None)

    def test_failure_with_a_reason_is_valid(self) -> None:
        record = delivered(status=DeliveryStatus.FAILED, detail="ConnectionError: timeout")
        assert record.status is DeliveryStatus.FAILED
        assert record.detail == "ConnectionError: timeout"

    def test_blank_reason_is_rejected(self) -> None:
        with pytest.raises(IncoherentDeliveryError):
            delivered(status=DeliveryStatus.FAILED, detail="   ")


class TestInvariants:
    def test_naive_datetime_is_rejected(self) -> None:
        # 원장은 시간순 집계의 근거다. tz 없는 시각은 조용히 집계를 틀리게 만든다.
        with pytest.raises(InvalidLedgerEntryError):
            delivered(attempted_at=datetime(2026, 8, 9, 12, 0))  # noqa: DTZ001

    def test_blank_channel_is_rejected(self) -> None:
        with pytest.raises(InvalidLedgerEntryError):
            delivered(channel="  ")
