"""StoreObservations — ObservationPort 구현.

카탈로그 키를 저장소 네임스페이스+키 접두사로 옮기고, 저장된 문서를 Evidence로 만든다.

키 규약은 CompositeBackend와 같다: 라우트 접두사(`/store/`)는 제거되고
나머지(`/criteria/a.json`)가 스토어 키가 된다. 에이전트가 쓴 것을 그대로 읽는다.
"""

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from deepagents.backends.utils import create_file_data
from langgraph.store.memory import InMemoryStore
from src.application.agents.services.catalog import JUDGMENT_CATALOG
from src.domain.agents.errors import MalformedObservationError, TenantScopeViolationError
from src.domain.agents.interfaces.observation import ObservationQuery
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.persistence import paths
from src.infrastructure.agents.persistence.observation_repo import (
    StoreObservations,
    catalog_path_prefix,
)

STORE_A = StoreId("store-001")
STORE_B = StoreId("store-002")

RECORD = {
    "source_uri": "https://law.go.kr/x",
    "anchor": "제3조 제1항",
    "quote": "영업시간을 게시하여야 한다",
    "observed_at": "2026-08-08T00:00:00+00:00",
}


def repo_for(store: InMemoryStore, store_id: StoreId) -> StoreObservations:
    return StoreObservations(store=store, store_id=store_id, stale_sources=lambda: ())


def seed(store: InMemoryStore, namespace: tuple[str, ...], key: str, payload: Any) -> None:
    store.put(namespace, key, dict(create_file_data(json.dumps(payload, ensure_ascii=False))))


class TestCatalogPathMapping:
    def test_every_catalog_key_has_a_path(self) -> None:
        # 카탈로그에 항목을 추가하고 경로를 안 붙이면 조용히 빈 결과가 된다.
        for key in JUDGMENT_CATALOG:
            assert catalog_path_prefix(key).startswith("/")

    def test_owner_operations_maps_to_the_store_operations_prefix(self) -> None:
        # 관측 1-B 결정: 사장님 행동 기록은 /store/operations/.
        assert catalog_path_prefix("owner_operations") == paths.OPERATIONS_PREFIX

    def test_case_history_maps_to_the_ledger(self) -> None:
        # 에이전트 행동 기록은 /ledger/. 읽기만 한다.
        assert catalog_path_prefix("case_history") == paths.LEDGER_PREFIX

    def test_unknown_key_raises_rather_than_returning_empty(self) -> None:
        with pytest.raises(KeyError):
            catalog_path_prefix("no_such_key")


class TestFetch:
    def test_reads_a_single_record(self) -> None:
        store = InMemoryStore()
        seed(store, ("store", STORE_A.value), "/criteria/a.json", RECORD)
        items = repo_for(store, STORE_A).fetch(ObservationQuery(STORE_A, "criteria"))
        assert [item.anchor for item in items] == ["제3조 제1항"]

    def test_reads_a_list_of_records_from_one_document(self) -> None:
        store = InMemoryStore()
        seed(store, ("store", STORE_A.value), "/criteria/a.json", [RECORD, RECORD])
        items = repo_for(store, STORE_A).fetch(ObservationQuery(STORE_A, "criteria"))
        assert len(items) == 2

    def test_returns_empty_when_nothing_is_stored(self) -> None:
        store = InMemoryStore()
        items = repo_for(store, STORE_A).fetch(ObservationQuery(STORE_A, "criteria"))
        assert list(items) == []

    def test_ignores_documents_outside_the_catalog_prefix(self) -> None:
        store = InMemoryStore()
        seed(store, ("store", STORE_A.value), "/profile/p.json", RECORD)
        items = repo_for(store, STORE_A).fetch(ObservationQuery(STORE_A, "criteria"))
        assert list(items) == []

    def test_reads_the_ledger_for_case_history(self) -> None:
        store = InMemoryStore()
        seed(store, ("ledger", STORE_A.value), "/case-1.json", RECORD)
        items = repo_for(store, STORE_A).fetch(ObservationQuery(STORE_A, "case_history"))
        assert len(items) == 1

    def test_reads_the_shared_namespace_for_external_notices(self) -> None:
        store = InMemoryStore()
        seed(store, ("shared",), "/notices/n1.json", RECORD)
        items = repo_for(store, STORE_A).fetch(ObservationQuery(STORE_A, "external_notice"))
        assert len(items) == 1

    def test_parses_observed_at_as_timezone_aware(self) -> None:
        store = InMemoryStore()
        seed(store, ("store", STORE_A.value), "/criteria/a.json", RECORD)
        item = repo_for(store, STORE_A).fetch(ObservationQuery(STORE_A, "criteria"))[0]
        assert item.observed_at == datetime(2026, 8, 8, tzinfo=UTC)

    def test_falls_back_to_file_modified_time_when_record_has_no_observed_at(self) -> None:
        store = InMemoryStore()
        seed(store, ("store", STORE_A.value), "/criteria/a.json", {**RECORD, "observed_at": None})
        item = repo_for(store, STORE_A).fetch(ObservationQuery(STORE_A, "criteria"))[0]
        assert item.observed_at is not None
        assert item.observed_at.tzinfo is not None


class TestIsolation:
    def test_one_store_cannot_read_another_stores_observations(self) -> None:
        store = InMemoryStore()
        seed(store, ("store", STORE_A.value), "/criteria/a.json", RECORD)
        items = repo_for(store, STORE_B).fetch(ObservationQuery(STORE_B, "criteria"))
        assert list(items) == []

    def test_query_store_id_must_match_the_repository_scope(self) -> None:
        # 질의가 스코프와 다르면 조용히 다른 매장을 읽는 대신 실패한다.
        store = InMemoryStore()
        with pytest.raises(TenantScopeViolationError):
            repo_for(store, STORE_A).fetch(ObservationQuery(STORE_B, "criteria"))

    def test_shared_notices_are_visible_to_every_store(self) -> None:
        store = InMemoryStore()
        seed(store, ("shared",), "/notices/n1.json", RECORD)
        for store_id in (STORE_A, STORE_B):
            items = repo_for(store, store_id).fetch(ObservationQuery(store_id, "external_notice"))
            assert len(items) == 1


class TestMalformedDocumentsFailLoudly:
    def test_invalid_json_raises_with_the_path(self) -> None:
        store = InMemoryStore()
        store.put(
            ("store", STORE_A.value), "/criteria/bad.json", dict(create_file_data("{not json"))
        )
        with pytest.raises(MalformedObservationError, match="bad.json"):
            repo_for(store, STORE_A).fetch(ObservationQuery(STORE_A, "criteria"))

    def test_record_missing_an_anchor_raises(self) -> None:
        # 조용히 건너뛰면 "근거가 없다"가 아니라 "근거를 못 읽었다"가 감춰진다.
        store = InMemoryStore()
        seed(store, ("store", STORE_A.value), "/criteria/a.json", {"source_uri": "x", "quote": "y"})
        with pytest.raises(MalformedObservationError):
            repo_for(store, STORE_A).fetch(ObservationQuery(STORE_A, "criteria"))

    def test_record_that_is_not_an_object_raises(self) -> None:
        store = InMemoryStore()
        seed(store, ("store", STORE_A.value), "/criteria/a.json", ["문자열은 레코드가 아니다"])
        with pytest.raises(MalformedObservationError, match="객체가 아닙니다"):
            repo_for(store, STORE_A).fetch(ObservationQuery(STORE_A, "criteria"))

    def test_unparseable_observed_at_raises(self) -> None:
        store = InMemoryStore()
        seed(store, ("store", STORE_A.value), "/criteria/a.json", {**RECORD, "observed_at": "어제"})
        with pytest.raises(MalformedObservationError, match="해석할 수 없습니다"):
            repo_for(store, STORE_A).fetch(ObservationQuery(STORE_A, "criteria"))

    def test_naive_observed_at_raises_rather_than_assuming_a_timezone(self) -> None:
        # naive datetime은 신선도 계산을 조용히 틀리게 만든다.
        store = InMemoryStore()
        seed(
            store,
            ("store", STORE_A.value),
            "/criteria/a.json",
            {**RECORD, "observed_at": "2026-08-08T00:00:00"},
        )
        with pytest.raises(MalformedObservationError, match="timezone"):
            repo_for(store, STORE_A).fetch(ObservationQuery(STORE_A, "criteria"))
