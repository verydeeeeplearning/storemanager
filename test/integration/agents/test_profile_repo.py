"""매장 프로필 어댑터 — 적격 축의 입력.

가장 중요한 동작은 **프로필이 없을 때**다. 없다고 활성으로 가정하면 등록되지 않은
매장에 알림이 나가고, 그것이 설계서 13장의 오적격이다.
"""

import json
from typing import Any

import pytest
from langgraph.store.memory import InMemoryStore
from src.domain.agents.errors import MalformedObservationError
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.persistence.profile_repo import StoreProfiles

STORE_A = StoreId("store-001")
STORE_B = StoreId("store-002")


def seed(store: InMemoryStore, payload: Any, *, store_id: StoreId = STORE_A) -> None:
    content = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    store.put(
        ("store", store_id.value),
        "/profile/store.json",
        {"content": content, "encoding": "utf-8"},
    )


class TestMissingProfileIsInactive:
    def test_unknown_store_is_inactive(self) -> None:
        # 모르는 매장에는 알림을 보내지 않는다. 판정이 나가지 않는 쪽으로 기운다.
        assert StoreProfiles(InMemoryStore()).get(STORE_A).active is False

    def test_another_stores_profile_does_not_count(self) -> None:
        store = InMemoryStore()
        seed(store, {"active": True}, store_id=STORE_B)
        assert StoreProfiles(store).get(STORE_A).active is False

    def test_non_profile_documents_are_ignored(self) -> None:
        store = InMemoryStore()
        store.put(("store", STORE_A.value), "/criteria/a.json", {"content": '{"active": true}'})
        assert StoreProfiles(store).get(STORE_A).active is False


class TestReadsProfileFields:
    def test_reads_active_flag(self) -> None:
        store = InMemoryStore()
        seed(store, {"active": True})
        assert StoreProfiles(store).get(STORE_A).active is True

    def test_reads_business_types(self) -> None:
        store = InMemoryStore()
        seed(store, {"active": True, "business_types": ["cafe", "bakery"]})
        assert StoreProfiles(store).get(STORE_A).business_types == frozenset({"cafe", "bakery"})

    def test_reads_attributes(self) -> None:
        store = InMemoryStore()
        seed(store, {"active": True, "attributes": {"area_m2": "42"}})
        assert StoreProfiles(store).get(STORE_A).attributes["area_m2"] == "42"

    def test_active_defaults_to_true_when_the_profile_exists(self) -> None:
        # 프로필이 있다는 것 자체가 등록됐다는 뜻이다. 명시가 없으면 영업 중으로 본다.
        store = InMemoryStore()
        seed(store, {"business_types": ["cafe"]})
        assert StoreProfiles(store).get(STORE_A).active is True

    def test_explicit_inactive_is_honoured(self) -> None:
        store = InMemoryStore()
        seed(store, {"active": False})
        assert StoreProfiles(store).get(STORE_A).active is False

    def test_carries_the_store_id(self) -> None:
        store = InMemoryStore()
        seed(store, {"active": True})
        assert StoreProfiles(store).get(STORE_A).store_id == STORE_A


class TestMalformedProfilesFailLoudly:
    def test_invalid_json_raises(self) -> None:
        store = InMemoryStore()
        seed(store, "{not json")
        with pytest.raises(MalformedObservationError, match="JSON"):
            StoreProfiles(store).get(STORE_A)

    def test_non_object_raises(self) -> None:
        store = InMemoryStore()
        seed(store, ["cafe"])
        with pytest.raises(MalformedObservationError, match="객체가 아닙니다"):
            StoreProfiles(store).get(STORE_A)

    def test_business_types_that_is_not_a_list_raises(self) -> None:
        store = InMemoryStore()
        seed(store, {"business_types": "cafe"})
        with pytest.raises(MalformedObservationError, match="business_types"):
            StoreProfiles(store).get(STORE_A)

    def test_attributes_that_is_not_an_object_raises(self) -> None:
        store = InMemoryStore()
        seed(store, {"attributes": ["42"]})
        with pytest.raises(MalformedObservationError, match="attributes"):
            StoreProfiles(store).get(STORE_A)
