"""에이전트 그래프 경로는 매장 ID 없는 run 을 구동하지 않는다. PLAN_70 Phase 4 (4.3, 4.8).

## 결함

매장 ID 가 없는 run(`identity.store_id is None`)이 `parts._agent_context` 에서
`StoreId(str(None))`, 즉 `StoreId("None")` 이 되어 그대로 구동된다. `StoreId` 의 패턴이
"None" 을 통과시키고, `resolve_store_id` 는 파이썬 `None` 만 거절하기 때문이다. 결과로
저장 공간이 `("store", "None")`, `("ledger", "None")` 이 되어 매장 없는 run 이 모두 같은
공간을 공유하고, 매장 단위 지시문은 빈 공간을 읽고 조용히 '해당 없음' 으로 끝난다.
같은 테넌트 안의 일이라 다른 테넌트로 새지는 않는다. 지금 운영에서 이 경로에 닿는
매장 없는 run 은 없고, Phase 5 가 대화 run 을 이 경로에 올리기 전에 막는 예방 조치다.

## 이 파일이 재는 것

1. 변환 지점 `parts._agent_context`: 매장 ID 가 없거나 자리표시 문자열이면 단독으로 불러도
   `TenantScopeViolationError` 로 거부한다(driver 앞 검사에 이은 두 번째 방어).
2. `require_store_scope`: 두 곳이 공유하는 검사 함수.
3. `resolve_store_id`: 이미 문자열이 된 'None', 'null', 'undefined' (대소문자 무시)를 거절한다.
4. 양성 대조군: 정상 매장 ID 는 그대로 통과하고, 'none' 이 이름에 들어간 정상 ID 는 막히지 않는다.

driver 쪽 거부(조사 착수 전)는 `test_agent_driver_refuses_a_storeless_run.py` 가 잰다.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from src.domain.agents.errors import TenantScopeViolationError
from src.domain.agents.value_objects.ids import StoreId
from src.infrastructure.agents import context as agent_context
from src.infrastructure.agents.context import StoreOsContext, resolve_store_id
from src.infrastructure.composition import parts

pytestmark = pytest.mark.security

_STORE = "33333333-3333-4333-8333-333333333333"

_SENTINELS = ["None", "none", "NONE", "null", "Null", "undefined", "UNDEFINED"]


# ---------------------------------------------------------------------------
# 1. 변환 지점은 단독으로 불러도 거부한다
# ---------------------------------------------------------------------------


def _ctx_with_store(store_id: Any) -> Any:
    return SimpleNamespace(identity=SimpleNamespace(store_id=store_id))


@pytest.mark.parametrize("store_id", [None, "", "   ", *_SENTINELS])
def test_the_context_conversion_refuses_a_missing_or_placeholder_store(store_id: Any) -> None:
    with pytest.raises(TenantScopeViolationError, match="store"):
        parts._agent_context(_ctx_with_store(store_id))


@pytest.mark.parametrize("store_id", [_STORE, "store-001", "None-Mart", "nullable.store"])
def test_the_context_conversion_keeps_a_real_store(store_id: str) -> None:
    context = parts._agent_context(_ctx_with_store(store_id))

    assert context == StoreOsContext(store_id=StoreId(store_id))


# ---------------------------------------------------------------------------
# 2. require_store_scope 와 resolve_store_id 의 두 번째 방어
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("store_id", [None, "", "   ", *_SENTINELS])
def test_require_store_scope_refuses_a_missing_or_placeholder_store(store_id: Any) -> None:
    with pytest.raises(TenantScopeViolationError, match="store"):
        agent_context.require_store_scope(SimpleNamespace(store_id=store_id))


def test_require_store_scope_refuses_an_identity_without_the_attribute() -> None:
    with pytest.raises(TenantScopeViolationError, match="store"):
        agent_context.require_store_scope(SimpleNamespace())


def test_require_store_scope_returns_the_store_id_value_object() -> None:
    assert agent_context.require_store_scope(SimpleNamespace(store_id=_STORE)) == StoreId(_STORE)


def _runtime(store_id: Any) -> Any:
    return SimpleNamespace(context=SimpleNamespace(store_id=store_id))


@pytest.mark.parametrize("raw", _SENTINELS)
def test_resolve_store_id_refuses_a_placeholder_that_was_already_stringified(raw: str) -> None:
    """이미 'None' 문자열이 된 컨텍스트는 값 객체 불변식을 통과하므로 따로 거절해야 한다."""
    with pytest.raises(TenantScopeViolationError, match="store"):
        resolve_store_id(_runtime(raw))
    with pytest.raises(TenantScopeViolationError, match="store"):
        resolve_store_id(_runtime(StoreId(raw)))


@pytest.mark.parametrize("raw", ["store-001", _STORE, "None-Mart", "nullable.store"])
def test_resolve_store_id_keeps_a_real_store(raw: str) -> None:
    assert resolve_store_id(_runtime(raw)) == StoreId(raw)
    assert resolve_store_id(_runtime(StoreId(raw))) == StoreId(raw)
