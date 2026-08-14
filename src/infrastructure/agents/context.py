"""런타임 컨텍스트와 매장 스코프 해석.

`create_deep_agent(context_schema=StoreOsContext)`로 주입되며,
미들웨어와 namespace 팩토리가 여기서 매장 스코프를 읽는다.

이 값은 **호출자가 코드로** 넣는다. 모델이 채우는 값이 아니다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.domain.agents.errors import ActorScopeViolationError, TenantScopeViolationError
from src.domain.agents.value_objects.actor import Actor
from src.domain.agents.value_objects.ids import StoreId


@dataclass(frozen=True, slots=True)
class StoreOsContext:
    """한 런의 불변 컨텍스트."""

    store_id: StoreId

    actor: Actor | None = None
    """행위자. 7A에서 도입. 집행·승인 경계가 필요한 경로에서만 요구된다.
    기존 조립(store_id만)은 그대로 성립하도록 선택 필드로 둔다."""


def resolve_store_id(runtime: Any) -> StoreId:
    """런타임 컨텍스트에서 매장 ID를 꺼낸다.

    `StoreBackend._get_namespace()`는 그래프 밖에서 호출되면 runtime으로 `None`을
    넘긴다. 그 경우 조용히 넘어가지 않고 명시적으로 실패해야 한다 —
    스코프 없는 조회가 성공하는 편이 훨씬 위험하다.

    Raises:
        TenantScopeViolationError: 런타임·컨텍스트가 없거나 store_id가 비었을 때.
    """
    if runtime is None:
        msg = (
            "런타임 컨텍스트 없이 매장 스코프 자원에 접근했습니다. "
            "그래프 실행 컨텍스트 안에서만 호출하거나 store를 명시하세요."
        )
        raise TenantScopeViolationError(msg)

    context = getattr(runtime, "context", None)
    if context is None:
        msg = "런타임에 context가 없습니다. context_schema=StoreOsContext로 조립하세요."
        raise TenantScopeViolationError(msg)

    store_id = getattr(context, "store_id", None)
    if store_id is None:
        msg = f"컨텍스트에 store_id가 없습니다: {context!r}"
        raise TenantScopeViolationError(msg)

    # 문자열로 들어와도 값 객체 불변식을 다시 통과시킨다.
    return store_id if isinstance(store_id, StoreId) else StoreId(str(store_id))


def resolve_actor(runtime: Any) -> Actor:
    """런타임 컨텍스트에서 행위자를 꺼낸다.

    집행·승인 경계를 판단하려면 "누가 시켰는가"가 있어야 한다. 없이 진행하면
    주체 없는 집행이 되므로, `resolve_store_id`와 같은 방식으로 명시적으로 실패한다.

    Raises:
        ActorScopeViolationError: 런타임·컨텍스트·actor 중 하나라도 없을 때.
    """
    if runtime is None:
        msg = (
            "런타임 컨텍스트 없이 행위자를 요구했습니다. 그래프 실행 컨텍스트 안에서만 호출하세요."
        )
        raise ActorScopeViolationError(msg)

    context = getattr(runtime, "context", None)
    if context is None:
        msg = "런타임에 context가 없습니다. context_schema=StoreOsContext로 조립하세요."
        raise ActorScopeViolationError(msg)

    actor = getattr(context, "actor", None)
    if not isinstance(actor, Actor):
        msg = f"컨텍스트에 actor가 없습니다: {context!r}. 집행·승인 경로는 행위자를 요구합니다."
        raise ActorScopeViolationError(msg)

    return actor
