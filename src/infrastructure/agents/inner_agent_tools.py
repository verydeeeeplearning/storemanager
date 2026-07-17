"""Bounded inner-agent 툴 스키마 선언 (진단 #22 — composition root 인라인 정의 추출).

이 4개 `@tool`은 **스키마 전용 스텁**이다 — LangChain inner agent에 툴 시그니처/설명을
노출하되, 실제 실행은 Store OS policy middleware(ToolPolicyGateway + ToolExecutionRegistry)가
소유한다. 따라서 본체는 항상 fail-closed(RuntimeError)로, 미들웨어를 우회한 직접 호출을 막는다.
composition root(`_build_default_graph_runtime`)는 이 목록을 `build_bounded_inner_agent`에 주입한다.
"""

from __future__ import annotations

from langchain_core.tools import tool


@tool
def okf_search(
    query: str,
    type: str | None = None,
    tags: list[str] | None = None,
) -> str:
    """Search approved Store OS knowledge and return one opaque result reference."""
    raise RuntimeError("inner read tool must be executed by the Store OS policy middleware")


@tool
def check_manual_submission(check_id: str) -> str:
    """Load one tenant-scoped manual check and return its opaque state reference."""
    raise RuntimeError("inner read tool must be executed by the Store OS policy middleware")


@tool
def review_labor_calculation(calculation_id: str) -> str:
    """Load one store-scoped labor calculation as a redacted reviewed projection."""
    raise RuntimeError("inner read tool must be executed by the Store OS policy middleware")


@tool
def propose_soft_memory(
    kind: str,
    key: str,
    value: str,
    confidence: float,
    ttl_days: int,
) -> str:
    """Emit one narrow preference candidate; the outer runtime owns review staging."""
    raise RuntimeError("memory candidates must be captured by the Store OS middleware")


# composition root가 inner agent에 주입하는 정본 목록(주입 순서 보존).
INNER_AGENT_SCHEMA_TOOLS = (
    okf_search,
    check_manual_submission,
    review_labor_calculation,
    propose_soft_memory,
)
