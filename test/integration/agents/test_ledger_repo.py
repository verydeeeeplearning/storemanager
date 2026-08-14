"""원장 어댑터 — 운영에서 실제로 도는 구현.

원장이 유일한 진실이다. 예산 집계도 중복 탐색도 여기서 읽는다 —
별도 카운터를 두면 원장과 어긋났을 때 어느 쪽이 맞는지 알 수 없다.
"""

import json
from datetime import UTC, date, datetime, timedelta

from langgraph.store.memory import InMemoryStore
from src.domain.agents.entities.disposition import Disposition
from src.domain.agents.entities.evidence import Evidence
from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.entities.ledger import LedgerEntry
from src.domain.agents.value_objects.enums import CriterionSource, DispositionReason, JudgmentType
from src.domain.agents.value_objects.ids import CaseId, StoreId
from src.infrastructure.agents.persistence.ledger_repo import (
    StoreCaseSimilarity,
    StoreLedger,
    StoreSignalBudget,
    read_entries,
    serialize,
)

STORE_A = StoreId("store-001")
STORE_B = StoreId("store-002")
TODAY = date(2026, 8, 9)
NOW = datetime(2026, 8, 9, 12, 0, tzinfo=UTC)


def candidate(claim: str = "영업시간 게시 의무 대상이다", **overrides: object) -> JudgmentCandidate:
    defaults: dict[str, object] = {
        "judgment_type": JudgmentType.ELIGIBILITY,
        "criterion_source": CriterionSource.STATUTORY,
        "claim": claim,
        "evidence": (
            Evidence(
                source_uri="https://law.go.kr/x",
                anchor="제3조",
                quote="게시하여야 한다",
                observed_at=NOW,
            ),
        ),
        "impact_score": 0.5,
    }
    return JudgmentCandidate(**{**defaults, **overrides})  # type: ignore[arg-type]


def entry(
    disposition: Disposition,
    *,
    store_id: StoreId = STORE_A,
    case_id: str = "case-0001",
    claim: str = "영업시간 게시 의무 대상이다",
    decided_at: datetime = NOW,
) -> LedgerEntry:
    return LedgerEntry(
        store_id=store_id,
        case_id=CaseId(case_id),
        candidate=candidate(claim),
        disposition=disposition,
        decided_at=decided_at,
    )


class TestAppendOnlyWrites:
    def test_records_an_entry(self) -> None:
        store = InMemoryStore()
        StoreLedger(store).record(entry(Disposition.passed()))
        assert len(list(read_entries(store, STORE_A))) == 1

    def test_two_entries_in_the_same_instant_do_not_collide(self) -> None:
        # 같은 순간에 두 처분이 나면 키가 겹쳐 하나가 사라질 수 있다.
        store = InMemoryStore()
        ledger = StoreLedger(store)
        ledger.record(entry(Disposition.passed()))
        ledger.record(entry(Disposition.rejected(DispositionReason.NO_EVIDENCE)))
        assert len(list(read_entries(store, STORE_A))) == 2

    def test_entries_are_scoped_by_store(self) -> None:
        store = InMemoryStore()
        StoreLedger(store).record(entry(Disposition.passed()))
        assert list(read_entries(store, STORE_B)) == []

    def test_entries_are_grouped_under_their_case(self) -> None:
        store = InMemoryStore()
        StoreLedger(store).record(entry(Disposition.passed(), case_id="case-0042"))
        keys = [item.key for item in store.search(("ledger", STORE_A.value))]
        assert keys[0].startswith("/case-0042/")


class TestSerializationKeepsWhatPhaseNineNeeds:
    def test_records_the_verdict_and_reason(self) -> None:
        payload = serialize(entry(Disposition.rejected(DispositionReason.NO_EVIDENCE)))
        assert payload["disposition"]["verdict"] == "reject"
        assert payload["disposition"]["reason"] == "no_evidence"

    def test_records_the_rejected_candidate_itself(self) -> None:
        # 기각된 후보가 오프라인 Reviewer의 학습 입력이다. 버리면 배울 것이 없다.
        payload = serialize(entry(Disposition.rejected(DispositionReason.NO_EVIDENCE)))
        assert payload["candidate"]["claim"] == "영업시간 게시 의무 대상이다"
        assert payload["candidate"]["evidence"][0]["anchor"] == "제3조"

    def test_records_the_merge_target(self) -> None:
        payload = serialize(entry(Disposition.merged(into=CaseId("case-0007"))))
        assert payload["disposition"]["merged_into"] == "case-0007"

    def test_records_the_next_review_time(self) -> None:
        payload = serialize(entry(Disposition.held(until=NOW + timedelta(days=30))))
        assert payload["disposition"]["next_review_at"] is not None

    def test_is_json_serializable(self) -> None:
        json.dumps(serialize(entry(Disposition.passed())), ensure_ascii=False)


class TestSignalBudgetCountsFromTheLedger:
    def test_counts_only_emitted_signals(self) -> None:
        store = InMemoryStore()
        ledger = StoreLedger(store)
        ledger.record(entry(Disposition.passed()))
        ledger.record(entry(Disposition.rejected(DispositionReason.NO_EVIDENCE)))
        ledger.record(entry(Disposition.demoted()))
        assert StoreSignalBudget(store).count_emitted(STORE_A, TODAY) == 1

    def test_counts_only_that_day(self) -> None:
        store = InMemoryStore()
        ledger = StoreLedger(store)
        ledger.record(entry(Disposition.passed()))
        ledger.record(entry(Disposition.passed(), decided_at=NOW - timedelta(days=1)))
        assert StoreSignalBudget(store).count_emitted(STORE_A, TODAY) == 1

    def test_counts_are_scoped_by_store(self) -> None:
        store = InMemoryStore()
        StoreLedger(store).record(entry(Disposition.passed()))
        assert StoreSignalBudget(store).count_emitted(STORE_B, TODAY) == 0

    def test_empty_ledger_counts_zero(self) -> None:
        assert StoreSignalBudget(InMemoryStore()).count_emitted(STORE_A, TODAY) == 0


class TestCaseSimilarity:
    def test_finds_an_open_case_with_the_same_claim(self) -> None:
        store = InMemoryStore()
        StoreLedger(store).record(entry(Disposition.passed(), case_id="case-0007"))
        found = StoreCaseSimilarity(store).find_recent_similar(STORE_A, candidate())
        assert found == CaseId("case-0007")

    def test_normalizes_whitespace_and_case(self) -> None:
        store = InMemoryStore()
        StoreLedger(store).record(
            entry(Disposition.passed(), case_id="case-0007", claim="Posting  Hours Required")
        )
        found = StoreCaseSimilarity(store).find_recent_similar(
            STORE_A, candidate("posting hours required")
        )
        assert found == CaseId("case-0007")

    def test_different_claims_do_not_merge(self) -> None:
        store = InMemoryStore()
        StoreLedger(store).record(entry(Disposition.passed(), claim="다른 사안"))
        assert StoreCaseSimilarity(store).find_recent_similar(STORE_A, candidate()) is None

    def test_rejected_cases_are_not_merge_targets(self) -> None:
        # 기각된 사안이 다시 올라오면 그것은 새 판단 기회다. 합치면 영원히 묻힌다.
        store = InMemoryStore()
        StoreLedger(store).record(
            entry(Disposition.rejected(DispositionReason.NO_EVIDENCE), case_id="case-0007")
        )
        assert StoreCaseSimilarity(store).find_recent_similar(STORE_A, candidate()) is None

    def test_held_cases_are_merge_targets(self) -> None:
        # 보류 중인 사안에 같은 판정이 또 오면 새 케이스를 열 이유가 없다.
        store = InMemoryStore()
        StoreLedger(store).record(
            entry(Disposition.held(until=NOW + timedelta(days=30)), case_id="case-0007")
        )
        found = StoreCaseSimilarity(store).find_recent_similar(STORE_A, candidate())
        assert found == CaseId("case-0007")

    def test_other_stores_cases_are_invisible(self) -> None:
        store = InMemoryStore()
        StoreLedger(store).record(entry(Disposition.passed(), case_id="case-0007"))
        assert StoreCaseSimilarity(store).find_recent_similar(STORE_B, candidate()) is None

    def test_empty_ledger_finds_nothing(self) -> None:
        similarity = StoreCaseSimilarity(InMemoryStore())
        assert similarity.find_recent_similar(STORE_A, candidate()) is None


class TestReadEntriesIsResilientToBlanks:
    def test_skips_entries_without_content(self) -> None:
        store = InMemoryStore()
        store.put(("ledger", STORE_A.value), "/case-x/blank.json", {"content": ""})
        assert list(read_entries(store, STORE_A)) == []


class TestAggregationSurvivesCorruptRecords:
    """집계는 원장 전체를 훑는다. 레코드 하나가 깨졌다고 예산 집계가 죽으면
    알림이 통째로 멈춘다 — 집계는 알아볼 수 없는 레코드를 세지 않고 넘어간다.

    깨진 레코드 자체를 발견하는 일은 Phase 9 오프라인 Reviewer의 몫이다.
    """

    def _put(self, store: InMemoryStore, payload: dict[str, object]) -> None:
        store.put(
            ("ledger", STORE_A.value),
            "/case-x/broken.json",
            {"content": json.dumps(payload), "encoding": "utf-8"},
        )

    def test_unknown_verdict_is_not_counted(self) -> None:
        store = InMemoryStore()
        self._put(store, {"disposition": {"verdict": "허가"}, "decided_at": NOW.isoformat()})
        assert StoreSignalBudget(store).count_emitted(STORE_A, TODAY) == 0

    def test_unknown_verdict_is_not_a_merge_target(self) -> None:
        store = InMemoryStore()
        self._put(
            store,
            {
                "case_id": "case-x",
                "disposition": {"verdict": "허가"},
                "candidate": {"claim": "영업시간 게시 의무 대상이다"},
            },
        )
        assert StoreCaseSimilarity(store).find_recent_similar(STORE_A, candidate()) is None

    def test_missing_decision_time_is_not_counted(self) -> None:
        store = InMemoryStore()
        self._put(store, {"disposition": {"verdict": "pass"}})
        assert StoreSignalBudget(store).count_emitted(STORE_A, TODAY) == 0

    def test_unparseable_decision_time_is_not_counted(self) -> None:
        store = InMemoryStore()
        self._put(store, {"disposition": {"verdict": "pass"}, "decided_at": "어제"})
        assert StoreSignalBudget(store).count_emitted(STORE_A, TODAY) == 0
