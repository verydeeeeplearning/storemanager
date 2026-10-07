"""런타임 컨텍스트의 Actor 필드 — 호출자가 코드로 싣는다.

매장 스코프(store_id)와 마찬가지로 Actor도 **호출자가 코드로** 주입한다.
모델이 채우는 값이 아니다.

2026-10-07 PLAN_70 B3: 컨텍스트에서 Actor 를 꺼내던 `resolve_actor` 는 호출처가 시험뿐이라
지웠다(운영은 `resolve_store_id` 만 쓴다). 매장 스코프 해석 시험은 `test_namespaces.py` 에 있다.
"""

from dataclasses import FrozenInstanceError

import pytest
from src.domain.agents.value_objects.actor import Actor
from src.domain.agents.value_objects.enums import ActorRole, Autonomy
from src.domain.agents.value_objects.ids import ActorId, StoreId
from src.infrastructure.agents.context import StoreOsContext

OWNER = Actor(
    actor_id=ActorId("owner-001"),
    role=ActorRole.OWNER,
    autonomy=Autonomy.EXECUTE_WITH_APPROVAL,
)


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
