"""RetrievalResult 4종 — 설계서 6장 / 12장 계약.

    found  → Analyst로.        Searcher 촉발 안 함
    absent → 내부에 없음 확정.  Searcher 촉발 안 함
    unknown→ 못 찾음, 단정 불가. Searcher 촉발
    stale  → 신선도 임계 초과.   Searcher 촉발

`absent`와 `unknown`을 가른 것이 여기서 값을 한다. 구분이 없으면 조회가 빌 때마다
Searcher가 돌아 비용이 터진다.
"""

from datetime import UTC, datetime

import pytest
from src.domain.agents.entities.evidence import Evidence
from src.domain.agents.errors import IncoherentRetrievalResultError
from src.domain.agents.value_objects.retrieval import RetrievalResult, RetrievalStatus

EVIDENCE = Evidence(
    source_uri="store://profile",
    anchor="business_hours",
    quote="09:00-22:00",
    observed_at=datetime(2026, 8, 8, tzinfo=UTC),
)


class TestSearchTrigger:
    @pytest.mark.parametrize(
        ("status", "triggers"),
        [
            (RetrievalStatus.FOUND, False),
            (RetrievalStatus.ABSENT, False),
            (RetrievalStatus.UNKNOWN, True),
            (RetrievalStatus.STALE, True),
        ],
    )
    def test_only_unknown_and_stale_trigger_the_searcher(
        self, status: RetrievalStatus, triggers: bool
    ) -> None:
        assert status.triggers_search is triggers

    def test_absent_does_not_trigger_search(self) -> None:
        # 이 한 줄이 lazy 수집 모델의 비용을 결정한다.
        assert RetrievalResult.absent().triggers_search is False

    def test_unknown_triggers_search(self) -> None:
        assert RetrievalResult.unknown().triggers_search is True

    def test_the_four_statuses_are_exhaustive(self) -> None:
        assert {s.value for s in RetrievalStatus} == {"found", "absent", "unknown", "stale"}


class TestCoherenceInvariants:
    def test_found_requires_items(self) -> None:
        # "찾았는데 아무것도 없다"는 성립하지 않는다.
        with pytest.raises(IncoherentRetrievalResultError):
            RetrievalResult(status=RetrievalStatus.FOUND, items=())

    def test_stale_requires_items(self) -> None:
        # stale은 "있는데 낡았다"이다. 없으면 unknown이다.
        with pytest.raises(IncoherentRetrievalResultError):
            RetrievalResult(status=RetrievalStatus.STALE, items=())

    def test_absent_must_not_carry_items(self) -> None:
        with pytest.raises(IncoherentRetrievalResultError):
            RetrievalResult(status=RetrievalStatus.ABSENT, items=(EVIDENCE,))

    def test_unknown_must_not_carry_items(self) -> None:
        with pytest.raises(IncoherentRetrievalResultError):
            RetrievalResult(status=RetrievalStatus.UNKNOWN, items=(EVIDENCE,))


class TestConstructors:
    def test_found_carries_its_items(self) -> None:
        result = RetrievalResult.found((EVIDENCE,))
        assert result.status is RetrievalStatus.FOUND
        assert result.items == (EVIDENCE,)

    def test_stale_carries_its_items(self) -> None:
        assert RetrievalResult.stale((EVIDENCE,)).items == (EVIDENCE,)

    def test_absent_and_unknown_are_empty(self) -> None:
        assert RetrievalResult.absent().items == ()
        assert RetrievalResult.unknown().items == ()

    def test_result_is_immutable(self) -> None:
        result = RetrievalResult.absent()
        with pytest.raises(AttributeError):
            result.status = RetrievalStatus.FOUND  # type: ignore[misc]
