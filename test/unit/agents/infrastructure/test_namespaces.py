"""namespace 팩토리 — 매장 격리의 근원.

프롬프트가 아니라 이 함수들이 매장을 결정한다.
"""

from dataclasses import dataclass
from types import SimpleNamespace

import pytest
from src.domain.agents.errors import InvalidIdentifierError, TenantScopeViolationError
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents.context import StoreOsContext, resolve_store_id
from src.infrastructure.agents.persistence.namespaces import (
    ledger_namespace,
    shared_namespace,
    store_namespace,
)


@dataclass
class _FakeRuntime:
    context: object


def runtime_for(store_id: str) -> _FakeRuntime:
    return _FakeRuntime(context=StoreOsContext(store_id=StoreId(store_id)))


class TestStoreScopedNamespaces:
    def test_store_namespace_is_scoped_by_store_id(self) -> None:
        assert store_namespace(runtime_for("store-001")) == ("store", "store-001")

    def test_ledger_namespace_is_scoped_by_store_id(self) -> None:
        assert ledger_namespace(runtime_for("store-001")) == ("ledger", "store-001")

    def test_different_stores_never_share_a_namespace(self) -> None:
        a = store_namespace(runtime_for("store-001"))
        b = store_namespace(runtime_for("store-002"))
        assert a != b

    def test_store_and_ledger_are_separate_namespaces_for_the_same_store(self) -> None:
        rt = runtime_for("store-001")
        assert store_namespace(rt) != ledger_namespace(rt)


class TestSharedNamespace:
    def test_shared_is_store_independent(self) -> None:
        # 캐시가 매장 무관 공용인 것이 lazy 수집 비용을 흡수하는 지점이다.
        assert shared_namespace(runtime_for("store-001")) == shared_namespace(
            runtime_for("store-002")
        )

    def test_shared_works_without_a_runtime(self) -> None:
        assert shared_namespace(None) == ("shared",)


class TestScopeResolutionFailsLoudly:
    def test_missing_runtime_raises_instead_of_defaulting(self) -> None:
        # 스코프 없는 조회가 조용히 성공하는 편이 훨씬 위험하다.
        with pytest.raises(TenantScopeViolationError):
            store_namespace(None)

    def test_missing_context_raises(self) -> None:
        with pytest.raises(TenantScopeViolationError):
            store_namespace(SimpleNamespace(context=None))

    def test_context_without_store_id_raises(self) -> None:
        with pytest.raises(TenantScopeViolationError):
            store_namespace(SimpleNamespace(context=SimpleNamespace()))

    def test_raw_string_store_id_is_revalidated(self) -> None:
        rt = SimpleNamespace(context=SimpleNamespace(store_id="store-001"))
        assert resolve_store_id(rt) == StoreId("store-001")

    def test_raw_string_store_id_with_traversal_is_rejected(self) -> None:
        rt = SimpleNamespace(context=SimpleNamespace(store_id="../other"))
        with pytest.raises(InvalidIdentifierError):
            resolve_store_id(rt)
