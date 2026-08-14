"""배송 레코드의 원장 적재 — 처분 레코드와 섞이지 않는다.

배송 레코드와 처분 레코드는 같은 `/ledger/{store}` 네임스페이스를 공유한다.
그러나 집계(예산·중복)는 처분만 봐야 하므로, `read_entries`는 처분만 돌려주고
배송은 `read_deliveries`로 따로 읽는다. 섞이면 예산 집계가 배송 레코드를
처분으로 오인한다.
"""

from datetime import UTC, datetime

from langgraph.store.memory import InMemoryStore
from src.domain.agents.entities.delivery import DeliveryRecord
from src.domain.agents.entities.disposition import Disposition
from src.domain.agents.entities.evidence import Evidence
from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.entities.ledger import LedgerEntry
from src.domain.agents.value_objects.enums import CriterionSource, DeliveryStatus, JudgmentType
from src.domain.agents.value_objects.ids import CaseId, StoreId
from src.infrastructure.agents.persistence.ledger_repo import (
    StoreLedger,
    read_deliveries,
    read_entries,
)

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


def disposition_entry() -> LedgerEntry:
    return LedgerEntry(
        store_id=STORE,
        case_id=CASE,
        candidate=CANDIDATE,
        disposition=Disposition.passed(),
        decided_at=NOW,
    )


def delivery(status: DeliveryStatus, detail: str | None = None) -> DeliveryRecord:
    return DeliveryRecord(
        store_id=STORE,
        case_id=CASE,
        channel="console",
        status=status,
        attempted_at=NOW,
        detail=detail,
    )


class TestDeliveryRecordsRoundTrip:
    def test_a_delivered_record_is_readable(self) -> None:
        store = InMemoryStore()
        StoreLedger(store).record_delivery(delivery(DeliveryStatus.DELIVERED))
        records = list(read_deliveries(store, STORE))
        assert len(records) == 1
        assert records[0]["status"] == DeliveryStatus.DELIVERED.value

    def test_a_failed_record_keeps_its_detail(self) -> None:
        store = InMemoryStore()
        StoreLedger(store).record_delivery(delivery(DeliveryStatus.FAILED, "ConnectionError"))
        record = next(iter(read_deliveries(store, STORE)))
        assert record["status"] == DeliveryStatus.FAILED.value
        assert record["detail"] == "ConnectionError"


class TestDeliveryDoesNotPolluteDispositionReads:
    def test_read_entries_ignores_delivery_records(self) -> None:
        # 예산 집계가 배송 레코드를 처분으로 세면 안 된다.
        store = InMemoryStore()
        ledger = StoreLedger(store)
        ledger.record(disposition_entry())
        ledger.record_delivery(delivery(DeliveryStatus.DELIVERED))
        assert len(list(read_entries(store, STORE))) == 1

    def test_read_deliveries_ignores_disposition_records(self) -> None:
        store = InMemoryStore()
        ledger = StoreLedger(store)
        ledger.record(disposition_entry())
        ledger.record_delivery(delivery(DeliveryStatus.FAILED, "boom"))
        assert len(list(read_deliveries(store, STORE))) == 1
