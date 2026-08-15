"""수집 멈춤을 관측 경로에 노출한다 (PLAN_46 Phase 6.2c).

MON-03 지시문은 이렇게 말한다:

> `retrieve_external_notice` 로 수집된 공고를 검색합니다. 결과가 비어도 "없다"고
> 단정하지 마십시오 — best_effort 검색이라 없음을 증명하지 못합니다.

`QueryMode.BEST_EFFORT`는 이 문장의 **정적** 절반이다 — 언제나 같은 답을 준다.
그것만으로는 두 가지 빈 결과를 가를 수 없다:

| 상황 | 큐 | 진짜 의미 |
|---|---|---|
| 소스가 신선한데 공고가 없다 | 비어 있음 | 실제로 없다 |
| 소스가 3주째 안 돌았다 | 비어 있음 | **있는데 못 봤다** |

둘을 못 가르면 에이전트는 매일 "모르겠습니다"만 낼 수 있다 — 안전하지만 쓸모없다.
소스 헬스가 그 차이를 만든다. 그래서 위반이 있을 때 **관측 결과 자체에** 근거로
합류시킨다. 애매한 답 옆에 애매함의 이유를 놓는 것이 요점이다.
"""

from __future__ import annotations

import json

import pytest
from deepagents.backends.utils import create_file_data
from langgraph.store.memory import InMemoryStore
from src.domain.agents.interfaces.observation import ObservationQuery
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.persistence.observation_repo import (
    COLLECTION_STALL_URI,
    StoreObservations,
)

STORE_A = StoreId("store-001")

_NOTICE = {
    "source_uri": "https://www.bizinfo.go.kr/PBLN-1",
    "anchor": "지원내용",
    "quote": "소상공인 경영개선 자금을 지원한다",
    "observed_at": "2026-08-14T00:00:00+00:00",
}


def _store_with_notice() -> InMemoryStore:
    store = InMemoryStore()
    store.put(("shared",), "/notices/PBLN-1.json", create_file_data(json.dumps(_NOTICE)))
    return store


def _repo(store: InMemoryStore, stale: tuple[str, ...] | Exception) -> StoreObservations:
    def probe() -> tuple[str, ...]:
        if isinstance(stale, Exception):
            raise stale
        return stale

    return StoreObservations(store=store, store_id=STORE_A, stale_sources=probe)


def _notices(repo: StoreObservations) -> list:
    return list(repo.fetch(ObservationQuery(STORE_A, "external_notice")))


class TestStaleSourceSurfaces:
    def test_stale_source_adds_a_marker(self) -> None:
        found = _notices(_repo(_store_with_notice(), ("bizinfo",)))
        assert any(item.source_uri == COLLECTION_STALL_URI for item in found)

    def test_fresh_source_adds_nothing(self) -> None:
        # 위반이 없으면 조용하다 — 매 판정마다 잡음을 얹지 않는다.
        found = _notices(_repo(_store_with_notice(), ()))
        assert [item.source_uri for item in found] == [_NOTICE["source_uri"]]

    def test_marker_appears_even_when_there_are_no_notices(self) -> None:
        """🚨 이 경우가 요점이다 — 빈 결과야말로 이유가 필요하다."""
        found = _notices(_repo(InMemoryStore(), ("bizinfo",)))
        assert [item.source_uri for item in found] == [COLLECTION_STALL_URI]

    def test_marker_names_the_stalled_source(self) -> None:
        found = _notices(_repo(InMemoryStore(), ("bizinfo",)))
        assert "bizinfo" in found[0].anchor

    def test_every_stalled_source_gets_its_own_marker(self) -> None:
        found = _notices(_repo(InMemoryStore(), ("bizinfo", "law")))
        assert sorted(item.anchor for item in found) == ["bizinfo", "law"]

    def test_marker_has_no_observed_at(self) -> None:
        """`observed_at=None`은 "신선도를 확인할 수 없다"는 뜻이다(Evidence 계약)."""
        found = _notices(_repo(InMemoryStore(), ("bizinfo",)))
        assert found[0].observed_at is None


class TestMarkerIsNotMistakenForANotice:
    def test_marker_uri_is_internal(self) -> None:
        # 외부 URL처럼 보이면 에이전트가 공고로 인용할 수 있다.
        assert COLLECTION_STALL_URI.startswith("storeos://")

    def test_marker_quote_states_it_is_a_collection_gap(self) -> None:
        found = _notices(_repo(InMemoryStore(), ("bizinfo",)))
        assert "수집" in found[0].quote


class TestOnlyTheAmbiguousCatalogIsAnnotated:
    def test_store_profile_is_not_annotated(self) -> None:
        """`store_profile`은 EXHAUSTIVE다 — 비면 진짜로 없다. 표시가 붙으면 안 된다."""
        found = list(
            _repo(InMemoryStore(), ("bizinfo",)).fetch(ObservationQuery(STORE_A, "store_profile"))
        )
        assert found == []


class TestProbeFailureIsFailClosed:
    def test_probe_error_still_produces_a_marker(self) -> None:
        """🔒 헬스를 못 읽으면 '이상 없음'이 아니라 '확인 불가'다.

        여기서 조용히 넘어가면 DB가 죽은 날 에이전트가 가장 자신 있게 "없음"을
        단정한다 — 정확히 반대로 움직여야 한다.
        """
        found = _notices(_repo(InMemoryStore(), RuntimeError("헬스 조회 실패")))
        assert [item.source_uri for item in found] == [COLLECTION_STALL_URI]

    def test_probe_error_does_not_escape(self) -> None:
        # 판정 전체를 죽이지는 않는다 — 관측은 계속되고 불확실성만 얹는다.
        _notices(_repo(_store_with_notice(), RuntimeError("헬스 조회 실패")))


class TestFreshnessProbeIsRequired:
    def test_constructing_without_a_probe_is_a_type_error(self) -> None:
        """🚨 기본값을 주면 아무도 안 꽂고, 경고는 영원히 안 뜬다(AlwaysGrounded 부류)."""
        with pytest.raises(TypeError):
            StoreObservations(store=InMemoryStore(), store_id=STORE_A)  # type: ignore[call-arg]
