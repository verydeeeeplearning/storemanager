"""EmitSignalUseCase — 발송하고, 발송 결과를 원장에 남긴다.

Test 5.4의 뼈대: 발송이 실패하면 원장에 FAILED 배송 레코드가 남아야 한다.
처분(pass)만 기록되고 발송 실패가 안 남으면, "보냈다고 원장에 썼는데 실제로는
안 갔다"는 조용한 실패가 된다 — 이 시스템이 가장 피하려는 것.
"""

from datetime import UTC, datetime

from src.application.agents.use_cases.emit_signal import EmitSignalUseCase
from src.domain.agents.entities.delivery import DeliveryRecord
from src.domain.agents.entities.evidence import Evidence
from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.value_objects.enums import CriterionSource, DeliveryStatus, JudgmentType
from src.domain.agents.value_objects.ids import CaseId, StoreId
from src.domain.value_objects.delivery_stage import DeliveryEvidence
from src.domain.value_objects.driver_data import DeliveryResult

NOW = datetime(2026, 8, 9, 12, 0, tzinfo=UTC)
STORE = StoreId("store-001")
CASE = CaseId("case-0001")

CANDIDATE = JudgmentCandidate(
    judgment_type=JudgmentType.ELIGIBILITY,
    criterion_source=CriterionSource.STATUTORY,
    claim="영업시간 게시 의무 대상이다",
    evidence=(Evidence(source_uri="https://law.go.kr/x", anchor="제3조", quote="게시하여야 한다"),),
    impact_score=0.5,
)


class FrozenClock:
    def now(self) -> datetime:
        return NOW


class CapturingDeliveryLedger:
    def __init__(self) -> None:
        self.deliveries: list[DeliveryRecord] = []

    def record(self, entry: object) -> None:  # LedgerPort.record (미사용)
        raise AssertionError("EmitSignalUseCase는 처분을 기록하지 않는다")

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


class ExplodingNotifier:
    def send(self, store_id: StoreId, case_id: CaseId, candidate: JudgmentCandidate) -> None:
        raise ConnectionError("채널에 닿지 못했습니다")


def build(notifier: object) -> tuple[EmitSignalUseCase, CapturingDeliveryLedger]:
    ledger = CapturingDeliveryLedger()
    use_case = EmitSignalUseCase(
        notifier=notifier,  # type: ignore[arg-type]
        ledger=ledger,
        clock=FrozenClock(),
        channel="console",
    )
    return use_case, ledger


class TestSuccessfulDelivery:
    def test_sends_to_the_notifier(self) -> None:
        notifier = RecordingNotifier()
        use_case, _ = build(notifier)
        use_case.execute(STORE, CASE, CANDIDATE)
        assert notifier.sent == [(STORE, CASE, CANDIDATE)]

    def test_records_a_delivered_outcome(self) -> None:
        use_case, ledger = build(RecordingNotifier())
        use_case.execute(STORE, CASE, CANDIDATE)
        assert len(ledger.deliveries) == 1
        assert ledger.deliveries[0].status is DeliveryStatus.DELIVERED

    def test_returns_the_delivered_record(self) -> None:
        use_case, _ = build(RecordingNotifier())
        record = use_case.execute(STORE, CASE, CANDIDATE)
        assert record.status is DeliveryStatus.DELIVERED
        assert record.case_id == CASE

    def test_delivered_record_carries_the_attempt_time_and_channel(self) -> None:
        use_case, ledger = build(RecordingNotifier())
        use_case.execute(STORE, CASE, CANDIDATE)
        record = ledger.deliveries[0]
        assert record.attempted_at == NOW
        assert record.channel == "app"


class TestFailedDelivery:
    def test_send_failure_is_recorded_as_failed_not_silent(self) -> None:
        # 핵심(Test 5.4): 발송 실패가 원장에 FAILED로 남는다. pass로 끝나지 않는다.
        use_case, ledger = build(ExplodingNotifier())
        use_case.execute(STORE, CASE, CANDIDATE)
        assert len(ledger.deliveries) == 1
        assert ledger.deliveries[0].status is DeliveryStatus.FAILED

    def test_failure_detail_names_the_cause(self) -> None:
        use_case, ledger = build(ExplodingNotifier())
        use_case.execute(STORE, CASE, CANDIDATE)
        detail = ledger.deliveries[0].detail or ""
        assert "ConnectionError" in detail

    def test_failure_returns_a_failed_record(self) -> None:
        use_case, _ = build(ExplodingNotifier())
        record = use_case.execute(STORE, CASE, CANDIDATE)
        assert record.status is DeliveryStatus.FAILED
        assert record.case_id == CASE
