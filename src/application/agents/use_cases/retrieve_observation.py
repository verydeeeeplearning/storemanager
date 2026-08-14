"""관측 조회 유스케이스.

빈 결과와 낡은 결과를 4종 상태로 분류한다. 이 분류가 Searcher 촉발 여부를
결정하므로, 여기의 판단 하나가 외부 탐색 비용 전체를 좌우한다.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta

from src.application.agents.services.catalog import CatalogEntry, QueryMode
from src.domain.agents.entities.evidence import Evidence
from src.domain.agents.interfaces.clock import ClockPort
from src.domain.agents.interfaces.observation import ObservationPort, ObservationQuery
from src.domain.agents.value_objects.ids import StoreId
from src.domain.agents.value_objects.retrieval import RetrievalResult


class RetrieveObservationUseCase:
    """카탈로그 항목 하나를 조회하고 상태를 판정한다."""

    def __init__(
        self,
        *,
        observations: ObservationPort,
        clock: ClockPort,
        freshness: timedelta,
    ) -> None:
        self._observations = observations
        self._clock = clock
        self._freshness = freshness

    def execute(self, store_id: StoreId, entry: CatalogEntry) -> RetrievalResult:
        items = tuple(self._observations.fetch(ObservationQuery(store_id, entry.key)))
        if not items:
            return self._classify_empty(entry.mode)
        return self._classify_by_freshness(items)

    def _classify_empty(self, mode: QueryMode) -> RetrievalResult:
        # 전수 확인이 가능한 경로만 "없음"을 단정할 수 있다.
        # 문서 검색은 top-k라서 못 찾은 것과 없는 것이 구별되지 않는다(설계서 6장).
        if mode is QueryMode.EXHAUSTIVE:
            return RetrievalResult.absent()
        return RetrievalResult.unknown()

    def _classify_by_freshness(self, items: tuple[Evidence, ...]) -> RetrievalResult:
        newest = self._newest_observation(items)
        if newest is None:
            # 신선도를 확인할 수 없으면 신선하다고 단정하지 않는다. 재확인이 안전하다.
            return RetrievalResult.stale(items)
        if self._clock.now() - newest > self._freshness:
            return RetrievalResult.stale(items)
        return RetrievalResult.found(items)

    @staticmethod
    def _newest_observation(items: Sequence[Evidence]) -> datetime | None:
        observed = [item.observed_at for item in items if item.observed_at is not None]
        for moment in observed:
            if moment.tzinfo is None:
                msg = (
                    f"Evidence.observed_at에 timezone이 없습니다: {moment!r}. "
                    "naive datetime은 신선도 계산을 조용히 틀리게 만듭니다."
                )
                raise ValueError(msg)
        return max(observed) if observed else None
