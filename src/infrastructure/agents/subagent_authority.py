"""도너 subagent 권위 봉인 — Phase 3.4 (C4).

PLAN: PLAN_45 Phase 3.4 · PLAN_27 §5 Task 7

도너 문서가 직접 말한다: **"여기 넣은 것이 Analyst가 할 수 있는 전부다."** 도구 목록이 곧
권위 경계인데 그 목록을 검사하는 코드가 없었다. 이 모듈은 `build_analyst`/`build_searcher`가
production에 배선되기 **전에** 먼저 만들었다(봉인은 배선 전에 해야 의미가 있다). 두 함수는
PLAN_46 Phase 6.1에서 배선됐고(`composition/runtime.py`의 `build_agent_subagents`), 만들 때
`seal_subagent`를 불러 이 봉인을 적용한다.

**막는 것**

1. 외부효과 도구(`execute`·`emit_signal`)는 자식에게 내려가지 않는다. 부모는 승인 stager와
   outbox 경계를 지고 있는데, 자식은 그 둘을 모른다 — 도구를 물려주면 경계가 복제되는 게
   아니라 **사라진다**.
2. canonical 레지스트리에 있는 도구는 **R0/R1까지만**. 레지스트리 밖 도구는 tier를 알 수
   없으므로 (1)의 이름 기반 차단이 유일한 방어선이다.
3. 격리를 깨는 키(`checkpointer`·`store`·`subagents`)는 거부한다.

**막지 않는 것 (구조가 이미 막는다 — 실측 `deepagents==0.7.5`)**

- subagent `create_agent_kwargs`에 checkpointer·store가 **없다** → 독립 영속 불가
- `SubAgent` TypedDict에 `subagents`가 **없다** → 손자 불가(깊이 ≤ 2, 요구 ≤3 충족)

둘 다 핀 고정 의존성이 주는 보장이라 업그레이드가 조용히 깰 수 있어
`test_subagent_authority.py`가 회귀 센서로 붙잡는다.

✅ **해소된 갭** (PLAN_46 Phase 7.4, 2026-08-15): 도너 도구가 canonical 레지스트리
**밖**이라 R-tier가 붙지 않던 문제. 도달 가능한 7종(`retrieve_*` 5 = R0 · `draft` = R1 ·
`emit_signal` = R2)이 `TOOL_SPECS`에 등재됐다. 그 전까지 아래 `_assert_tool_is_delegable`은
spec이 없어 **조용히 통과**했고 — 즉 (2)의 티어 상한이 도너 도구에 대해 아무 의미가
없었다 — 방어선은 (1)의 이름 기반 차단 하나뿐이었다. 이제 둘이다.

⚠️ `execute`는 여전히 레지스트리 밖이다. concierge 컷오버 전까지 production에 도달하지
않아 이번 등재 범위에서 제외했다(PLAN_45 Phase 3.5). 이름 기반 차단은 계속 유효하다.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.domain.errors import SubagentPolicyError
from src.domain.interfaces.ports import ActionRiskTier
from src.infrastructure.agents.tools.execute import EXECUTE_TOOL
from src.infrastructure.kernel.policy_hook import TOOL_SPECS

EFFECT_BEARING_TOOLS = frozenset({EXECUTE_TOOL, "emit_signal", "notify_send", "commit_grant"})
"""자식에게 절대 내려가지 않는 도구 — 승인·outbox 경계를 지는 것은 부모다.

🔴 **집행 도구는 리터럴이 아니라 상수로 참조한다** (PLAN_58 Phase 6.3, 2026-08-26).

여기 `"execute"` 라고 적혀 있었다. 도구 이름을 `agent_execute` 로 통일하는 순간 이
차단이 **조용히 빗나갔다** — 자식에게 집행 도구를 내려도 이름이 안 맞아 통과한다.

⚠️ 그리고 그 사고를 테스트가 못 잡는다. `test_subagent_authority.py` 가
   `@parametrize(sorted(EFFECT_BEARING_TOOLS))` 로 **이 목록을 따라** 돌기 때문에,
   목록이 틀리면 테스트도 같이 틀린 것을 검사하며 초록이다
   ([[sync-list-cannot-count-itself]]).

🔒 위 모듈 docstring 이 적어 둔 대로, 이 도구는 `TOOL_SPECS` 등재 전까지 **이름 기반
   차단이 유일한 방어선**이었다. 유일한 방어선을 리터럴로 두면 안 된다.
"""

_MAX_SUBAGENT_TIER = ActionRiskTier.R1
_FORBIDDEN_KEYS = ("checkpointer", "store", "subagents")

_TIER_ORDER = {tier: index for index, tier in enumerate(ActionRiskTier)}


def seal_subagent(spec: Mapping[str, Any]) -> dict[str, Any]:
    """subagent 사양을 검사하고 그대로 돌려준다. 위반이면 `SubagentPolicyError`.

    통과한 spec만 `create_deep_agent(subagents=…)`에 넘긴다.
    """
    name = spec.get("name", "<unnamed>")
    for key in _FORBIDDEN_KEYS:
        if key in spec:
            raise SubagentPolicyError(
                f"subagent {name!r} may not carry {key!r} — "
                "독립 영속·손자 생성은 격리를 깬다(PLAN_45 Phase 3.4 C4)"
            )
    tools = spec.get("tools")
    if tools is None:
        raise SubagentPolicyError(
            f"subagent {name!r} must declare tools — "
            "도구 목록이 곧 권위 경계라 없으면 판정할 수 없다"
        )
    for tool in tools:
        _assert_tool_is_delegable(tool, subagent=str(name))
    return dict(spec)


def _assert_tool_is_delegable(tool: Any, *, subagent: str) -> None:
    tool_name = getattr(tool, "name", None) or str(tool)
    if tool_name in EFFECT_BEARING_TOOLS:
        raise SubagentPolicyError(
            f"subagent {subagent!r} may not receive {tool_name!r} — "
            "외부효과 도구는 부모의 승인·outbox 경계에 묶여 있다"
        )
    spec = TOOL_SPECS.get(tool_name)
    if spec is None:
        # 레지스트리 밖 도구. tier를 모르므로 위 이름 기반 차단이 유일한 방어선이다.
        # 도달 가능한 도너 도구 7종은 Phase 7.4에서 등재돼 더 이상 이 가지로 오지 않는다 —
        # 여기 남는 것은 아직 미도달인 것들(`execute`)과 미래의 신규 도구다.
        return
    if _TIER_ORDER[spec.action_risk_tier] > _TIER_ORDER[_MAX_SUBAGENT_TIER]:
        raise SubagentPolicyError(
            f"subagent {subagent!r} may not receive {tool_name!r} at "
            f"{spec.action_risk_tier.value} — subagent 상한은 {_MAX_SUBAGENT_TIER.value}다"
        )
