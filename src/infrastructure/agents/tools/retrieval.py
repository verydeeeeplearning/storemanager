"""조회 툴 — 판정 카탈로그에서 생성한다.

Retriever는 에이전트가 아니라 도구 집합이다(설계서 6장). LLM이 질의를 지어내면
매장 스코프 보장이 깨지므로, 조회 가능한 것은 카탈로그에 선언된 것뿐이다.

툴 이름 목록도 카탈로그에서 파생된다. `TenantScopeMiddleware`가 이 목록으로
스코프 주입 대상을 고르므로, 손으로 관리하면 카탈로그와 어긋나 조용히 구멍이 생긴다.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Final

from langchain_core.tools import BaseTool, StructuredTool

from src.application.agents.services.catalog import JUDGMENT_CATALOG, CatalogEntry
from src.application.agents.use_cases.retrieve_observation import RetrieveObservationUseCase
from src.domain.agents.errors import DomainError
from src.domain.agents.value_objects.ids import StoreId
from src.domain.agents.value_objects.retrieval import RetrievalResult

RETRIEVAL_TOOL_PREFIX: Final = "retrieve_"

UseCaseFactory = Callable[[StoreId], RetrieveObservationUseCase]
"""매장 스코프에 고정된 유스케이스를 만든다. 조립은 composition root가 한다."""

_SCOPE_NOTE: Final = (
    "store_id는 시스템이 자동으로 채웁니다. 값을 지어내지 마세요 — 무시되고 덮어써집니다."
)


def retrieval_tool_name(catalog_key: str) -> str:
    return f"{RETRIEVAL_TOOL_PREFIX}{catalog_key}"


def retrieval_tool_names() -> frozenset[str]:
    """스코프 주입 대상 툴 이름. 카탈로그에서 파생되므로 항상 동기화된다."""
    return frozenset(retrieval_tool_name(key) for key in JUDGMENT_CATALOG)


def serialize(result: RetrievalResult) -> dict[str, Any]:
    """모델이 읽을 형태로. 4종 상태와 촉발 여부를 그대로 노출한다."""
    return {
        "status": result.status.value,
        "triggers_search": result.triggers_search,
        "items": [
            {
                "source_uri": item.source_uri,
                "anchor": item.anchor,
                "quote": item.quote,
                "observed_at": item.observed_at.isoformat() if item.observed_at else None,
            }
            for item in result.items
        ],
    }


def retrieval_handler(
    entry: CatalogEntry, make_use_case: UseCaseFactory
) -> Callable[[str], dict[str, Any]]:
    """카탈로그 항목 하나의 조회 핸들러(순수 함수).

    in-process StructuredTool과 MCP 서버가 **이 코어를 공유**한다 — 조회 로직이
    한 곳에만 있어야 두 전송 경로가 어긋나지 않는다.
    """

    def run(store_id: str) -> dict[str, Any]:
        try:
            scoped = StoreId(store_id)
            result = make_use_case(scoped).execute(scoped, entry)
        except DomainError as exc:
            # 모델에게 예외를 던지는 대신 상태로 알린다. 다만 성공으로 위장하지 않는다.
            return {"status": "error", "triggers_search": False, "items": [], "error": str(exc)}
        return serialize(result)

    return run


def retrieval_description(entry: CatalogEntry) -> str:
    return (
        f"{entry.description}\n\n"
        f"반환: status(found/absent/unknown/stale) + triggers_search + items[].\n"
        f"{_SCOPE_NOTE}"
    )


def _build_tool(entry: CatalogEntry, make_use_case: UseCaseFactory) -> BaseTool:
    return StructuredTool.from_function(
        func=retrieval_handler(entry, make_use_case),
        name=retrieval_tool_name(entry.key),
        description=retrieval_description(entry),
    )


def build_retrieval_tools(make_use_case: UseCaseFactory) -> list[BaseTool]:
    """카탈로그 전체에 대한 조회 툴."""
    return [_build_tool(entry, make_use_case) for entry in JUDGMENT_CATALOG.values()]
