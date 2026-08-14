"""RetrieveObservationUseCase — 상태 4종 분류.

설계서 6장: 문서 검색은 top-k라서 "없는 것"과 "못 찾은 것"이 구별되지 않는다.
전수 확인이 가능한 경우(DB 조회, 스키마 확정)만 absent를 반환하고,
문서 검색은 원칙적으로 unknown이다.
"""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import pytest
from src.application.agents.services.catalog import CatalogEntry, QueryMode
from src.application.agents.use_cases.retrieve_observation import RetrieveObservationUseCase
from src.domain.agents.entities.evidence import Evidence
from src.domain.agents.interfaces.observation import ObservationQuery
from src.domain.agents.value_objects.ids import StoreId
from src.domain.agents.value_objects.retrieval import RetrievalStatus

NOW = datetime(2026, 8, 8, 12, 0, tzinfo=UTC)
STORE = StoreId("store-001")

EXHAUSTIVE = CatalogEntry(
    key="store_profile",
    mode=QueryMode.EXHAUSTIVE,
    description="매장 프로필",
)
BEST_EFFORT = CatalogEntry(
    key="external_notice",
    mode=QueryMode.BEST_EFFORT,
    description="공고 문서 검색",
)


class FrozenClock:
    def __init__(self, now: datetime) -> None:
        self._now = now

    def now(self) -> datetime:
        return self._now


class StubObservations:
    """고정된 결과를 돌려주고 받은 질의를 기록한다."""

    def __init__(self, items: Sequence[Evidence] = ()) -> None:
        self.items = list(items)
        self.queries: list[ObservationQuery] = []

    def fetch(self, query: ObservationQuery) -> Sequence[Evidence]:
        self.queries.append(query)
        return self.items


def evidence_at(observed_at: datetime | None) -> Evidence:
    return Evidence(
        source_uri="store://profile",
        anchor="hours",
        quote="09:00-22:00",
        observed_at=observed_at,
    )


def build(
    items: Sequence[Evidence] = (),
    *,
    freshness_hours: int = 24,
) -> tuple[RetrieveObservationUseCase, StubObservations]:
    observations = StubObservations(items)
    use_case = RetrieveObservationUseCase(
        observations=observations,
        clock=FrozenClock(NOW),
        freshness=timedelta(hours=freshness_hours),
    )
    return use_case, observations


class TestEmptyResultDependsOnQueryMode:
    def test_exhaustive_query_with_no_items_is_absent(self) -> None:
        # 전수 확인이 가능한 경로만 "없음"을 단정할 수 있다.
        use_case, _ = build()
        assert use_case.execute(STORE, EXHAUSTIVE).status is RetrievalStatus.ABSENT

    def test_best_effort_query_with_no_items_is_unknown_never_absent(self) -> None:
        # 문서 검색이 비었다고 없는 것이 아니다. 여기서 absent를 내면 "없음"으로 오판한다.
        use_case, _ = build()
        assert use_case.execute(STORE, BEST_EFFORT).status is RetrievalStatus.UNKNOWN

    def test_absent_does_not_trigger_the_searcher(self) -> None:
        use_case, _ = build()
        assert use_case.execute(STORE, EXHAUSTIVE).triggers_search is False

    def test_unknown_triggers_the_searcher(self) -> None:
        use_case, _ = build()
        assert use_case.execute(STORE, BEST_EFFORT).triggers_search is True


class TestFreshness:
    def test_recent_items_are_found(self) -> None:
        use_case, _ = build([evidence_at(NOW - timedelta(hours=1))])
        assert use_case.execute(STORE, EXHAUSTIVE).status is RetrievalStatus.FOUND

    def test_items_past_the_threshold_are_stale(self) -> None:
        use_case, _ = build([evidence_at(NOW - timedelta(hours=25))])
        assert use_case.execute(STORE, EXHAUSTIVE).status is RetrievalStatus.STALE

    def test_threshold_boundary_is_still_fresh(self) -> None:
        use_case, _ = build([evidence_at(NOW - timedelta(hours=24))])
        assert use_case.execute(STORE, EXHAUSTIVE).status is RetrievalStatus.FOUND

    def test_freshest_item_decides(self) -> None:
        use_case, _ = build(
            [
                evidence_at(NOW - timedelta(hours=100)),
                evidence_at(NOW - timedelta(hours=2)),
            ]
        )
        assert use_case.execute(STORE, EXHAUSTIVE).status is RetrievalStatus.FOUND

    def test_unknown_observation_time_is_treated_as_stale(self) -> None:
        # 신선도를 확인할 수 없으면 신선하다고 단정하지 않는다. 재확인이 안전하다.
        use_case, _ = build([evidence_at(None)])
        assert use_case.execute(STORE, EXHAUSTIVE).status is RetrievalStatus.STALE

    def test_stale_still_carries_the_items_it_found(self) -> None:
        use_case, _ = build([evidence_at(NOW - timedelta(hours=100))])
        assert len(use_case.execute(STORE, EXHAUSTIVE).items) == 1

    def test_freshness_window_comes_from_configuration(self) -> None:
        use_case, _ = build([evidence_at(NOW - timedelta(hours=25))], freshness_hours=48)
        assert use_case.execute(STORE, EXHAUSTIVE).status is RetrievalStatus.FOUND


class TestQueryScoping:
    def test_query_carries_the_store_id_it_was_given(self) -> None:
        use_case, observations = build()
        use_case.execute(STORE, EXHAUSTIVE)
        assert observations.queries[0].store_id == STORE

    def test_query_carries_the_catalog_entry(self) -> None:
        use_case, observations = build()
        use_case.execute(STORE, EXHAUSTIVE)
        assert observations.queries[0].catalog_key == EXHAUSTIVE.key

    def test_each_call_issues_exactly_one_query(self) -> None:
        use_case, observations = build()
        use_case.execute(STORE, EXHAUSTIVE)
        assert len(observations.queries) == 1


class TestNaiveDatetimesAreRejected:
    def test_naive_observed_at_raises_rather_than_guessing_a_timezone(self) -> None:
        use_case, _ = build([evidence_at(datetime(2026, 8, 8, 12, 0))])  # noqa: DTZ001
        with pytest.raises(ValueError, match="timezone"):
            use_case.execute(STORE, EXHAUSTIVE)
