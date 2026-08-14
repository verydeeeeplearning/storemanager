"""근거 대조 격리 (Test 5.1).

설계서 7장: 근거 대조는 claim과 원문 발췌(quote)만 받는다. Analyst의 추론 과정은
넘기지 않는다. 추론까지 넘기면 검토자가 분석가의 논리에 끌려가 통과율만 오른다 —
자기 평가를 다른 모델로 하는 의미가 사라진다.

이 계약은 유스케이스가 GroundingPort를 부르는 지점에서 고정된다.
"""

from datetime import UTC, datetime, timedelta

from src.application.agents.use_cases.dispose_judgment import DisposeJudgmentUseCase
from src.domain.agents.entities.evidence import Evidence
from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.entities.ledger import LedgerEntry
from src.domain.agents.entities.store_profile import StoreProfile
from src.domain.agents.interfaces.grounding import GroundingPort
from src.domain.agents.value_objects.enums import CriterionSource, JudgmentType
from src.domain.agents.value_objects.ids import CaseId, StoreId

NOW = datetime(2026, 8, 9, 12, 0, tzinfo=UTC)
STORE = StoreId("store-001")

EVIDENCE = Evidence(
    source_uri="https://law.go.kr/x",
    anchor="제3조 제1항",
    quote="영업시간을 게시하여야 한다",
    observed_at=NOW - timedelta(hours=1),
)


class SpyGrounding:
    """근거 축에 무엇이 넘어가는지 그대로 붙잡는다."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[str, ...]]] = []

    def is_grounded(self, claim: str, quotes: tuple[str, ...]) -> bool:
        self.calls.append((claim, quotes))
        return True


class FrozenClock:
    def now(self) -> datetime:
        return NOW


class RecordingLedger:
    def __init__(self) -> None:
        self.entries: list[LedgerEntry] = []

    def record(self, entry: LedgerEntry) -> None:
        self.entries.append(entry)

    def record_delivery(self, record: object) -> None:
        raise AssertionError("처분 유스케이스는 배송을 기록하지 않는다")


class StubProfiles:
    def get(self, store_id: StoreId) -> StoreProfile:
        return StoreProfile(store_id=STORE, business_types=frozenset({"cafe"}))


class NoSimilar:
    def find_recent_similar(self, store_id: StoreId, item: JudgmentCandidate) -> CaseId | None:
        return None


class ZeroBudget:
    def count_emitted(self, store_id: StoreId, on: object) -> int:
        return 0


class SequentialCaseIds:
    def next_case_id(self, store_id: StoreId) -> CaseId:
        return CaseId("case-0001")


def build(grounding: GroundingPort) -> DisposeJudgmentUseCase:
    return DisposeJudgmentUseCase(
        ledger=RecordingLedger(),
        profiles=StubProfiles(),
        similarity=NoSimilar(),
        budget=ZeroBudget(),
        grounding=grounding,
        case_ids=SequentialCaseIds(),
        clock=FrozenClock(),
        daily_budget=5,
    )


def candidate() -> JudgmentCandidate:
    return JudgmentCandidate(
        judgment_type=JudgmentType.ELIGIBILITY,
        criterion_source=CriterionSource.STATUTORY,
        claim="영업시간 게시 의무 대상이다",
        evidence=(EVIDENCE,),
        impact_score=0.5,
        proposed_action="게시물을 붙이세요",  # 추론 과정에 준하는 부가 정보
    )


class TestGroundingReceivesOnlyClaimAndQuotes:
    def test_grounding_sees_the_claim_and_the_quote(self) -> None:
        spy = SpyGrounding()
        build(spy).execute(STORE, candidate())
        assert spy.calls == [("영업시간 게시 의무 대상이다", ("영업시간을 게시하여야 한다",))]

    def test_grounding_signature_exposes_no_reasoning_channel(self) -> None:
        # 시그니처 자체가 계약이다 — claim, quotes 외에는 넘길 자리가 없다.
        spy = SpyGrounding()
        build(spy).execute(STORE, candidate())
        _claim, quotes = spy.calls[0]
        assert all(isinstance(q, str) for q in quotes)
        assert "게시물을 붙이세요" not in quotes  # proposed_action은 새어나가지 않는다
