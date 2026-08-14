"""StoreBackend namespace 팩토리.

매장 격리가 여기서 성립한다. 프롬프트가 아니라 코드가 매장을 결정한다.
스코프 해석 자체는 `agents.context.resolve_store_id`가 담당한다.
"""

from __future__ import annotations

from typing import Any

from src.infrastructure.agents.context import resolve_store_id

__all__ = ["ledger_namespace", "resolve_store_id", "shared_namespace", "store_namespace"]


def store_namespace(runtime: Any) -> tuple[str, ...]:
    """`/store/` — 매장별 격리."""
    return ("store", resolve_store_id(runtime).value)


def ledger_namespace(runtime: Any) -> tuple[str, ...]:
    """`/ledger/` — 매장별 격리."""
    return ("ledger", resolve_store_id(runtime).value)


def shared_namespace(_runtime: Any) -> tuple[str, ...]:
    """`/shared/` — 매장 무관 공용.

    lazy 수집 모델의 비용 문제를 흡수하는 지점이라 의도적으로 스코프가 없다.
    대신 쓰기 권한이 Searcher에만 열린다.
    """
    return ("shared",)
