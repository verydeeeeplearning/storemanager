"""원장 레코드 불변식.

원장은 시간순 집계의 근거다 — 일일 예산도 신선도도 여기서 읽는다.
naive datetime이 하나 섞이면 집계가 조용히 틀어진다.
"""

from datetime import UTC, datetime

import pytest
from src.domain.agents.entities.disposition import Disposition
from src.domain.agents.entities.evidence import Evidence
from src.domain.agents.entities.judgment import JudgmentCandidate
from src.domain.agents.entities.ledger import LedgerEntry
from src.domain.agents.errors import InvalidLedgerEntryError
from src.domain.agents.value_objects.enums import CriterionSource, JudgmentType
from src.domain.agents.value_objects.ids import CaseId, StoreId

CANDIDATE = JudgmentCandidate(
    judgment_type=JudgmentType.ELIGIBILITY,
    criterion_source=CriterionSource.STATUTORY,
    claim="영업시간 게시 의무 대상이다",
    evidence=(Evidence(source_uri="u", anchor="제3조", quote="게시하여야 한다"),),
    impact_score=0.5,
)


def build(decided_at: datetime) -> LedgerEntry:
    return LedgerEntry(
        store_id=StoreId("store-001"),
        case_id=CaseId("case-0001"),
        candidate=CANDIDATE,
        disposition=Disposition.passed(),
        decided_at=decided_at,
    )


class TestDecidedAt:
    def test_accepts_timezone_aware_time(self) -> None:
        entry = build(datetime(2026, 8, 9, 12, 0, tzinfo=UTC))
        assert entry.decided_at.tzinfo is not None

    def test_rejects_naive_time(self) -> None:
        with pytest.raises(InvalidLedgerEntryError, match="timezone"):
            build(datetime(2026, 8, 9, 12, 0))  # noqa: DTZ001


class TestImmutability:
    def test_entry_cannot_be_edited_after_the_fact(self) -> None:
        # 원장은 append-only다. 수정 가능하면 처분 기록의 신뢰가 사라진다.
        entry = build(datetime(2026, 8, 9, 12, 0, tzinfo=UTC))
        with pytest.raises(AttributeError):
            entry.disposition = Disposition.demoted()  # type: ignore[misc]

    def test_carries_the_full_candidate(self) -> None:
        entry = build(datetime(2026, 8, 9, 12, 0, tzinfo=UTC))
        assert entry.candidate.claim == "영업시간 게시 의무 대상이다"
