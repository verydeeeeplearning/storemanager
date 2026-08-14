"""런타임 Actor 해석 — 컨텍스트가 행위자를 싣고, 코드가 읽는다.

매장 스코프(store_id)와 마찬가지로 Actor도 **호출자가 코드로** 주입한다.
모델이 채우는 값이 아니다. 없으면 조용히 넘어가지 않고 명시적으로 실패한다.
"""

from dataclasses import FrozenInstanceError
from typing import Any

import pytest
from src.domain.agents.errors import ActorScopeViolationError
from src.domain.agents.value_objects.actor import Actor
from src.domain.agents.value_objects.enums import ActorRole, Autonomy
from src.domain.agents.value_objects.ids import ActorId, StoreId
from src.infrastructure.agents.context import (
    StoreOsContext,
    resolve_actor,
    resolve_store_id,
)

OWNER = Actor(
    actor_id=ActorId("owner-001"),
    role=ActorRole.OWNER,
    autonomy=Autonomy.EXECUTE_WITH_APPROVAL,
)


class _Runtime:
    def __init__(self, context: Any) -> None:
        self.context = context


class TestContextCarriesActor:
    def test_context_holds_the_actor(self) -> None:
        ctx = StoreOsContext(store_id=StoreId("store-001"), actor=OWNER)
        assert ctx.actor == OWNER

    def test_actor_is_optional_for_backward_compatible_construction(self) -> None:
        # 기존 조립(store_id만)은 그대로 성립한다. Actor는 7A에서 도입된 확장 필드.
        ctx = StoreOsContext(store_id=StoreId("store-001"))
        assert ctx.actor is None

    def test_context_is_frozen(self) -> None:
        ctx = StoreOsContext(store_id=StoreId("store-001"), actor=OWNER)
        with pytest.raises(FrozenInstanceError):
            ctx.actor = None  # type: ignore[misc]


class TestResolveActor:
    def test_returns_the_injected_actor(self) -> None:
        runtime = _Runtime(StoreOsContext(store_id=StoreId("store-001"), actor=OWNER))
        assert resolve_actor(runtime) == OWNER

    def test_missing_actor_fails_loudly(self) -> None:
        # store_id만 있고 actor가 없는 컨텍스트에서 행위자를 요구하면 명시적 실패.
        runtime = _Runtime(StoreOsContext(store_id=StoreId("store-001")))
        with pytest.raises(ActorScopeViolationError):
            resolve_actor(runtime)

    def test_no_runtime_fails_loudly(self) -> None:
        with pytest.raises(ActorScopeViolationError):
            resolve_actor(None)

    def test_no_context_fails_loudly(self) -> None:
        with pytest.raises(ActorScopeViolationError):
            resolve_actor(_Runtime(None))


class TestStoreAndActorAreBothEnforced:
    def test_store_and_actor_resolved_from_the_same_context(self) -> None:
        # 매장 스코프와 행위자 스코프가 함께 강제된다 — 둘 다 컨텍스트에서만.
        runtime = _Runtime(StoreOsContext(store_id=StoreId("store-001"), actor=OWNER))
        assert resolve_store_id(runtime) == StoreId("store-001")
        assert resolve_actor(runtime) == OWNER
