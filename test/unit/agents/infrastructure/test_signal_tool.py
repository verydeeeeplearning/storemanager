"""알림 툴 — 게이트 뒤에 있다.

이 툴에는 검토 로직이 없다. 있으면 두 곳에서 판정하게 되고 둘이 어긋난다.
발송·배송 기록은 `EmitSignalUseCase`에 위임하고, 툴은 게이트가 주입한 매장·케이스를
넘기고 배송 결과만 모델에 돌려준다.
"""

from datetime import UTC, datetime
from typing import Any

import pytest
from src.application.agents.use_cases.emit_signal import EmitSignalUseCase
from src.domain.agents.entities.delivery import DeliveryRecord
from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.value_objects.ids import CaseId, StoreId
from src.domain.value_objects.delivery_stage import DeliveryEvidence
from src.domain.value_objects.driver_data import DeliveryResult
from src.infrastructure.agents.tools.signal import EMIT_SIGNAL_TOOL, build_emit_signal_tool

from test.support.notifiers import NullNotifier

NOW = datetime(2026, 8, 9, 12, 0, tzinfo=UTC)

GOOD_ARGS: dict[str, Any] = {
    "judgment_type": "eligibility",
    "criterion_source": "statutory",
    "claim": "영업시간 게시 의무 대상이다",
    "evidence": [
        {"source_uri": "https://law.go.kr/x", "anchor": "제3조", "quote": "게시하여야 한다"}
    ],
    "impact_score": 0.5,
    "store_id": "store-001",
    "case_id": "case-0001",
}


class FrozenClock:
    def now(self) -> datetime:
        return NOW


class CapturingLedger:
    def __init__(self) -> None:
        self.deliveries: list[DeliveryRecord] = []

    def record(self, entry: object) -> None:
        raise AssertionError("발송 유스케이스는 처분을 기록하지 않는다")

    def record_delivery(self, record: DeliveryRecord) -> None:
        self.deliveries.append(record)


class RecordingNotifier:
    def __init__(self) -> None:
        self.sent: list[tuple[StoreId, CaseId, JudgmentCandidate]] = []

    def send(
        self, store_id: StoreId, case_id: CaseId, candidate: JudgmentCandidate
    ) -> DeliveryResult:
        self.sent.append((store_id, case_id, candidate))
        return DeliveryResult(
            status="delivered",
            channel="app",
            target_id="synthetic-recipient",
            receipt_ref="synthetic:confirmed-reach",
            evidence=DeliveryEvidence(published_at=NOW, reached_at=NOW),
        )


def build_tool(notifier: object) -> tuple[Any, CapturingLedger]:
    ledger = CapturingLedger()
    emit = EmitSignalUseCase(
        notifier=notifier,  # type: ignore[arg-type]
        ledger=ledger,
        clock=FrozenClock(),
        channel="console",
    )
    return build_emit_signal_tool(emit), ledger


class TestEmission:
    def test_sends_to_the_notifier(self) -> None:
        notifier = RecordingNotifier()
        tool, _ = build_tool(notifier)
        tool.invoke(GOOD_ARGS)
        assert len(notifier.sent) == 1

    def test_carries_the_injected_store_and_case(self) -> None:
        notifier = RecordingNotifier()
        tool, _ = build_tool(notifier)
        tool.invoke(GOOD_ARGS)
        store_id, case_id, _ = notifier.sent[0]
        assert store_id == StoreId("store-001")
        assert case_id == CaseId("case-0001")

    def test_returns_the_case_it_was_emitted_under(self) -> None:
        tool, _ = build_tool(RecordingNotifier())
        assert tool.invoke(GOOD_ARGS) == {
            "status": "emitted",
            "case_id": "case-0001",
            "delivery_stage": "reached",
        }

    def test_records_the_delivery_outcome(self) -> None:
        tool, ledger = build_tool(RecordingNotifier())
        tool.invoke(GOOD_ARGS)
        assert len(ledger.deliveries) == 1

    def test_tool_name_is_stable_because_the_gate_matches_on_it(self) -> None:
        tool, _ = build_tool(NullNotifier())
        assert tool.name == EMIT_SIGNAL_TOOL


class ExplodingNotifier:
    def send(self, store_id: StoreId, case_id: CaseId, candidate: JudgmentCandidate) -> None:
        raise ConnectionError("채널에 닿지 못했습니다")


class TestDeliveryFailureIsSurfaced:
    def test_send_failure_returns_delivery_failed_not_emitted(self) -> None:
        # 발송이 실패하면 "emitted"라고 답하지 않는다 — 모델도 원장도 실패를 안다.
        tool, ledger = build_tool(ExplodingNotifier())
        result = tool.invoke(GOOD_ARGS)
        assert result["status"] == "delivery_failed"
        assert "ConnectionError" in (result["detail"] or "")
        assert ledger.deliveries[0].detail is not None


class TestUngatedCallsAreRefused:
    def test_missing_case_id_means_the_gate_was_bypassed(self) -> None:
        # case_id는 ReviewGate가 주입한다. 없다는 것은 게이트를 거치지 않았다는 뜻이다.
        notifier = RecordingNotifier()
        tool, _ = build_tool(notifier)
        args = {k: v for k, v in GOOD_ARGS.items() if k != "case_id"}
        with pytest.raises(RuntimeError, match="ReviewGate"):
            tool.invoke(args)
        assert notifier.sent == []


class TestNullNotifier:
    def test_a_null_notifier_does_not_prove_delivery(self) -> None:
        tool, _ = build_tool(NullNotifier())
        assert tool.invoke(GOOD_ARGS)["status"] == "delivery_unknown"
