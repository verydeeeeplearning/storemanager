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

EXECUTE_TOOL: Final = "agent_execute"
"""집행 도구의 **유일한 이름** (PLAN_58 Phase 6.3).

🔴 예전에는 `"execute"` 였고, 승인 봉투(`executor_seam.stage`)는 `"agent_execute"` 를
   기록했다. 승인 행은 `tool_name` 으로 무엇이 승인됐는지 되짚으므로, 갈린 동안 검토함은
   **도구를 되짚을 수 없었다** — 그런데 예외는 나지 않는다. 승인 행은 만들어지고
   되짚는 쪽만 조용히 실패한다.

🔒 봉투 쪽 이름을 택했다. 그쪽이 이미 DB 에 쓰여 있고(`approval_requests.target_kind` ·
   `outbox.job_type`), 지난 행을 소급해 고칠 수는 없기 때문이다.

🥇 그리고 `execute` 는 **소비자를 셀 수 없는 낱말**이었다 — 이 레포가 열거 도구의
   오진을 여러 번 겪었다([[grep-shaped-conclusions]]). `agent_execute` 로 검색하면
   그것만 나온다. `test/harness/test_execute_tool_name_is_one_name.py` 가 셋을 묶는다.
"""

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
