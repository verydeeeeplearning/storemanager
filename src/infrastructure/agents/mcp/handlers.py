"""MCP 툴 사양 — 전송(FastMCP)과 무관한 순수 목록.

핸들러 로직은 조회 유스케이스를 재사용하므로 InMemory로 hermetic 테스트된다.
FastMCP 등록(server.py)은 이 사양을 읽어 얇게 감싼다 — 조회 로직이 한 곳에만 있어야
in-process 경로와 MCP 경로가 어긋나지 않는다.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from src.application.agents.services.catalog import JUDGMENT_CATALOG
from src.application.agents.use_cases.emit_signal import EmitSignalUseCase
from src.infrastructure.agents.tools.retrieval import (
    UseCaseFactory,
    retrieval_description,
    retrieval_handler,
    retrieval_tool_name,
)
from src.infrastructure.agents.tools.signal import (
    EMIT_SIGNAL_TOOL,
    signal_description,
    signal_handler,
)


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """MCP로 노출할 툴 하나의 사양.

    `run`의 인자는 툴마다 다르다 — 조회는 `store_id` 하나, 알림은 후보 필드 전체.
    FastMCP가 등록 시 함수 서명을 그대로 읽어 스키마를 만든다.
    """

    name: str
    description: str
    run: Callable[..., dict[str, Any]]


def build_retrieval_specs(make_use_case: UseCaseFactory) -> list[ToolSpec]:
    """카탈로그 전체에 대한 조회 툴 사양. in-process 툴과 동일한 핸들러 코어를 쓴다."""
    return [
        ToolSpec(
            name=retrieval_tool_name(entry.key),
            description=retrieval_description(entry),
            run=retrieval_handler(entry, make_use_case),
        )
        for entry in JUDGMENT_CATALOG.values()
    ]


def build_signal_spec(emit: EmitSignalUseCase) -> ToolSpec:
    """알림(집행) 툴 사양. in-process 툴과 **같은 핸들러 코어**(`signal_handler`)를 쓴다.

    집행 툴이 MCP 서버에 있어도 게이트 보증은 유지된다 — `ReviewGate`(에이전트 측)가
    `case_id`를 `request.override`로 주입하고, 그 인자가 MCP 경계를 넘어 이 핸들러에
    도달한다(6A 실측). 이름이 `EMIT_SIGNAL_TOOL`과 같아야 게이트가 매칭한다.
    """
    return ToolSpec(
        name=EMIT_SIGNAL_TOOL,
        description=signal_description(),
        run=signal_handler(emit),
    )
