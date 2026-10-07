"""배송 레코드의 원장 적재 — 처분 레코드와 섞이지 않는다.

배송 레코드와 처분 레코드는 같은 `/ledger/{store}` 네임스페이스를 공유한다.
그러나 집계(예산·중복)는 처분만 봐야 하므로, `read_entries`는 처분만 돌려준다.
섞이면 예산 집계가 배송 레코드를 처분으로 오인한다.

2026-10-07 PLAN_70 B3: 배송 레코드만 읽던 `read_deliveries` 는 호출처가 시험뿐이라 지웠다.
배송 레코드가 원장에 남는다는 보증은 저장소를 직접 훑어 유지한다(`_stored_deliveries`).
"""

import json
from datetime import UTC, datetime

from langgraph.store.memory import InMemoryStore
from src.domain.agents.entities.delivery import DeliveryRecord
from src.domain.agents.entities.disposition import Disposition
from src.domain.agents.entities.evidence import Evidence
from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.entities.ledger import LedgerEntry
from src.domain.agents.value_objects.enums import CriterionSource, DeliveryStatus, JudgmentType
from src.domain.agents.value_objects.ids import CaseId, StoreId
from src.infrastructure.agents.persistence.ledger_repo import StoreLedger, read_entries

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


def _stored_deliveries(store: InMemoryStore) -> list[dict[str, object]]:
    """원장 네임스페이스에 실제로 남은 배송 레코드를 저장 형식 그대로 훑는다."""
    stored = (json.loads(item.value["content"]) for item in store.search(("ledger", STORE.value)))
    return [record for record in stored if record["kind"] == "delivery"]


class TestDeliveryRecordsRoundTrip:
    def test_a_delivered_record_is_stored(self) -> None:
        store = InMemoryStore()
        StoreLedger(store).record_delivery(delivery(DeliveryStatus.DELIVERED))
        records = _stored_deliveries(store)
        assert len(records) == 1
        assert records[0]["status"] == DeliveryStatus.DELIVERED.value

    def test_a_failed_record_keeps_its_detail(self) -> None:
        store = InMemoryStore()
        StoreLedger(store).record_delivery(delivery(DeliveryStatus.FAILED, "ConnectionError"))
        [record] = _stored_deliveries(store)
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
        assert len(_stored_deliveries(store)) == 1
