"""런타임 컨텍스트와 매장 스코프 해석.

`create_deep_agent(context_schema=StoreOsContext)`로 주입되며,
미들웨어와 namespace 팩토리가 여기서 매장 스코프를 읽는다.

이 값은 **호출자가 코드로** 넣는다. 모델이 채우는 값이 아니다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final

from src.domain.agents.errors import TenantScopeViolationError
from src.domain.agents.value_objects.ids import StoreId

_PLACEHOLDER_STORE_IDS: Final = frozenset({"none", "null", "undefined"})
"""매장 ID 자리에 값이 없다는 뜻으로 흘러 들어오는 문자열(대소문자 무시).

`str(None)` 같은 변환이 한 번 일어나면 값 객체 불변식(`StoreId` 패턴)은 "None" 을 정상
식별자로 통과시킨다. 운영 매장 ID 는 uuid 이고 시험은 `store-001` 꼴이라 이 값과 겹치지
않는다. 부분 문자열이 아니라 **전체 일치**만 막는다(`None-Mart` 같은 이름은 정상이다).
"""


@dataclass(frozen=True, slots=True)
class StoreOsContext:
    """한 런의 불변 컨텍스트."""

    store_id: StoreId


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
    result = store_id if isinstance(store_id, StoreId) else StoreId(str(store_id))
    # 🔒 두 번째 방어: 이미 "None" 문자열이 된 값은 위 불변식을 통과한다.
    _refuse_placeholder(result.value)
    return result


def _refuse_placeholder(raw: str) -> None:
    if raw.strip().lower() in _PLACEHOLDER_STORE_IDS:
        msg = f"store_id 가 실제 매장 ID 가 아니라 자리표시 문자열입니다: {raw!r}"
        raise TenantScopeViolationError(msg)


def require_store_scope(identity: Any) -> StoreId:
    """run 의 frozen identity 에서 매장 ID 를 꺼낸다. 없으면 에이전트 그래프로 구동하지 않는다.

    에이전트 그래프 경로(patrol, concierge)는 매장 단위 저장 공간(`/store/`, `/ledger/`)과
    매장 단위 지시문을 쓴다. 매장 ID 가 없는 run 을 `StoreId(str(None))` 으로 바꿔 돌리면
    그 run 들이 모두 같은 "None" 공간을 공유하고, 매장 단위 읽기가 빈 결과를 돌려 조용히
    '해당 없음' 으로 끝난다.

    두 곳에서 부른다. `build_agent_tick_driver` 의 driver 는 조사 착수 등 부수 효과보다
    **앞에서**, `parts._agent_context` 는 변환 지점에서 두 번째 방어로 부른다.

    Raises:
        TenantScopeViolationError: 매장 ID 가 없거나 비었거나 자리표시 문자열일 때.
    """
    raw = getattr(identity, "store_id", None)
    if raw is None or not str(raw).strip():
        msg = "store_id 가 없는 run 은 에이전트 그래프로 구동하지 않습니다."
        raise TenantScopeViolationError(msg)
    store_id = raw if isinstance(raw, StoreId) else StoreId(str(raw))
    _refuse_placeholder(store_id.value)
    return store_id
