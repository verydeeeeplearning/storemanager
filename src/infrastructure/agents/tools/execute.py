"""집행 툴 — `execute`.

집행은 매장을 대신해 바깥으로 나가는 행동이라 **사람 승인 경계(HITL)** 뒤에 둔다.
concierge에서 `HumanInTheLoopMiddleware`가 이 툴을 인터럽트한다. patrol(무인 배치)에는
아예 주지 않는다 — 승인할 사람이 없는 곳에서 인터럽트는 정지일 뿐이다.

`store_id`는 `TenantScopeMiddleware`가 주입한다. 모델이 채워도 덮어써진다.
"""

from __future__ import annotations

from typing import Final

from langchain_core.tools import BaseTool, StructuredTool

from src.domain.agents.interfaces.executor import ExecutorPort
from src.domain.agents.value_objects.ids import StoreId

EXECUTE_TOOL: Final = "execute"

_DESCRIPTION = """\
매장을 대신해 실제 행동을 집행합니다(게시·직원 전달 등).

이 툴은 사람 승인을 거칩니다 — 호출하면 사장님이 승인/편집/거부합니다. 거부되면
그대로 받아들이십시오. action은 무엇을 하는지, detail은 그 내용입니다.

store_id는 시스템이 채웁니다. 값을 지어내지 마십시오.
"""


def build_execute_tool(executor: ExecutorPort) -> BaseTool:
    """집행 툴. concierge에서 HITL로 감싸고 `ExecutorPort`에 위임한다."""

    def execute(action: str, detail: str, store_id: str = "") -> str:
        return executor.execute(StoreId(store_id), action, detail)

    return StructuredTool.from_function(func=execute, name=EXECUTE_TOOL, description=_DESCRIPTION)
