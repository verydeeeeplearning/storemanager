"""하위 에이전트 권위 봉인 — Phase 3.4 (C4), PLAN_70 Phase 4 (4.12)에서 등록부 파생으로 바꿨다.

PLAN: PLAN_45 Phase 3.4 · PLAN_27 §5 Task 7 · PLAN_70 Phase 4 (4.11, 4.12)

도너 문서가 직접 말한다: **"여기 넣은 것이 Analyst가 할 수 있는 전부다."** 도구 목록이 곧
권위 경계인데 그 목록을 검사하는 코드가 없었다. 이 모듈은 `build_analyst`/`build_searcher`가
production에 배선되기 **전에** 먼저 만들었다(봉인은 배선 전에 해야 의미가 있다). 두 함수는
PLAN_46 Phase 6.1에서 배선됐고(`composition/runtime.py`의 `build_agent_subagents`), 만들 때
`seal_subagent`를 불러 이 봉인을 적용한다. `assemble_deep_agent` 도 같은 봉인을 다시 적용하므로
봉인을 거치지 않은 spec 은 조립에 들어가지 못한다.

**막는 것**

1. 하위 에이전트는 조사 전용이고 읽기 도구만 받는다(0.4 A5). 받을 수 있는 도구는 등록부(4.11)에서
   규칙으로 정한다: 등록부에 있고, 외부 효과 종류가 '없음'이며, 위험 등급이 R1 이하이고, 범주가
   읽기(`read`, `context`, `driver`)인 도구다. 이름을 손으로 더하지 않는다.
2. 외부 효과가 있는 도구는 내려가지 않는다. 부모는 승인 stager와 outbox 경계를 지고 있는데, 자식은
   그 둘을 모른다 - 도구를 물려주면 경계가 복제되는 게 아니라 **사라진다**.
3. 효과가 '없음'이어도 상태를 바꾸거나 알림을 내는 도구(`emit_signal`, `draft`, `draft_grant_match`
   같은 쓰기·알림 도구)는 내려가지 않는다. 외부 효과 분류(받는 사람 기준)는 '사람 승인이 필요한가'를
   정하는 기준이고, '하위 에이전트가 받을 수 있는가'는 그보다 좁다(주 세션 결정 2026-10-08).
   등록부의 `emit_signal` 분류('없음')는 그대로 두고 범주·등급 규칙이 막는다.
4. 등록부에 없는 도구(런타임 MCP 도구 포함)는 효과를 알 수 없으므로 효과가 있는 것으로 보고 주지
   않는다.
5. 도구의 위험 등급은 부모 도구의 최고 등급을 넘지 못한다. '부모 권한을 넘지 못한다'는 도구 이름의
   부분집합이 아니라 등급과 효과 종류로 잰다. 운영 `searcher` 의 `web_search` 는 부모에 없는
   도구이고, 검색을 searcher 만 하게 하려는 설계다.
6. 격리를 깨는 키(`checkpointer`·`store`·`subagents`)는 거부한다. `runnable` 도 거부한다.
   `deepagents` 는 `runnable` 이 있으면 spec 의 `tools` 와 `middleware` 를 무시하고 그 그래프를
   그대로 쓰므로, 봉인과 상속 검사가 보지 못하는 도구를 하위 에이전트가 실행할 수 있다.

**막지 않는 것 (구조가 이미 막는다 - 실측 `deepagents==0.7.5`)**

- subagent `create_agent_kwargs`에 checkpointer·store가 **없다** → 독립 영속 불가
- `SubAgent` TypedDict에 `subagents`가 **없다** → 손자 불가(깊이 ≤ 2, 요구 ≤3 충족)

둘 다 핀 고정 의존성이 주는 보장이라 업그레이드가 조용히 깰 수 있어
`test_subagent_authority.py`가 회귀 센서로 붙잡는다.

**이 모듈이 보지 않는 것**: 부모 middleware 의 상속. 그것은 spec 의 `middleware` 에 실리는 것이고
`deep_agent_assembly.py` 의 조립 검사가 맡는다(`deepagents` 는 부모 `middleware=` 를 이름 있는
하위 에이전트에 상속하지 않는다).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from src.domain.errors import SubagentPolicyError
from src.domain.interfaces.ports import ActionRiskTier
from src.infrastructure.agents.external_effects import effect_of, tools_with_external_effect
from src.infrastructure.kernel.policy_hook import TOOL_SPECS

EFFECT_BEARING_TOOLS = tools_with_external_effect()
"""자식에게 절대 내려가지 않는 도구 - 외부 효과 등록부에서 파생한다 (PLAN_70 Phase 4 · 4.12).

승인·outbox 경계를 지는 것은 부모다. 이 집합은 손으로 적지 않고 등록부의 외부 효과 종류가
'없음'이 아닌 도구 이름으로 계산한다.

🔴 예전에는 `{EXECUTE_TOOL, "emit_signal", "notify_send", "commit_grant"}` 를 손으로 적었다.
   집행 도구를 `execute` 에서 `agent_execute` 로 개명했을 때 리터럴이 조용히 빗나갔고
   (PLAN_58 Phase 6.3), `test_subagent_authority.py` 가 이 목록을 따라 돌기 때문에 목록이
   틀리면 시험도 같이 틀린 것을 검사하며 초록이었다([[sync-list-cannot-count-itself]]).
   파생이면 도구가 등록부에 오르는 순간 이 집합에도 오른다.

`emit_signal` 은 이 집합에 없다. 점주에게 가는 앱 안 알림이라 효과 종류가 '없음'이기 때문이다
(4.0 결정). 그래도 자식에게는 내려가지 않는다. 이 집합은 '사람 승인이 필요한 도구'이고, 자식이
받을 수 있는 도구는 그보다 좁은 규칙(`_assert_tool_is_delegable`: 읽기 범주, 등급 R1 이하, 효과
'없음')이 정한다.
"""

_MAX_SUBAGENT_TIER = ActionRiskTier.R1
_SUBAGENT_CATEGORIES = frozenset({"read", "context", "driver"})
"""하위 에이전트가 받을 수 있는 도구 범주. 조회와 외부 조회만이다.

`domain`(초안 생성 등), `propose`, `commit`, `notify` 는 상태를 바꾸거나 알림을 낸다.
"""
_FORBIDDEN_KEYS = ("checkpointer", "store", "subagents", "runnable")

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
    tool_name = _tool_name(tool)
    if tool_name == "manager_inventory_context":
        raise SubagentPolicyError(
            "inventory context is bound to the parent's current Case and cannot be delegated"
        )
    effect = effect_of(tool_name)
    if effect is None:
        raise SubagentPolicyError(
            f"subagent {subagent!r} may not receive {tool_name!r} - "
            "외부 효과 등록부에 없는 도구는 효과를 알 수 없어 하위 에이전트에 주지 않는다"
        )
    if effect.requires_approval:
        raise SubagentPolicyError(
            f"subagent {subagent!r} may not receive {tool_name!r} - "
            f"외부효과 도구({effect.value})는 부모의 승인·outbox 경계에 묶여 있다"
        )
    spec = TOOL_SPECS.get(tool_name)
    if spec is None:
        raise SubagentPolicyError(
            f"subagent {subagent!r} may not receive {tool_name!r} - "
            "서버 도구 표(TOOL_SPECS)에 없는 프레임워크 도구는 spec 의 tools 로 주지 않는다"
        )
    if _TIER_ORDER[spec.action_risk_tier] > _TIER_ORDER[_MAX_SUBAGENT_TIER]:
        raise SubagentPolicyError(
            f"subagent {subagent!r} may not receive {tool_name!r} at "
            f"{spec.action_risk_tier.value} - subagent 상한은 {_MAX_SUBAGENT_TIER.value}다"
        )
    if spec.category not in _SUBAGENT_CATEGORIES:
        raise SubagentPolicyError(
            f"subagent {subagent!r} may not receive {tool_name!r} ({spec.category}) - "
            "하위 에이전트는 조사 전용이라 읽기 범주 도구만 받는다"
        )


def assert_within_parent_authority(spec: Mapping[str, Any], parent_tools: Sequence[Any]) -> None:
    """하위 도구의 위험 등급이 부모 도구의 최고 등급을 넘지 않는다.

    부모 도구 중 등록부(`TOOL_SPECS`)에 있는 것만 센다. 부모에 등록된 도구가 하나도 없으면
    최고 등급은 R0 이다. 효과 종류는 `seal_subagent` 가 '없음'만 허용하므로 부모의 효과를 넘을
    수 없다.
    """
    name = str(spec.get("name", "<unnamed>"))
    parent_tiers = [
        _TIER_ORDER[registered.action_risk_tier]
        for tool in parent_tools
        if (registered := TOOL_SPECS.get(_tool_name(tool))) is not None
    ]
    ceiling = max(parent_tiers, default=_TIER_ORDER[ActionRiskTier.R0])
    for tool in spec.get("tools") or ():
        tool_name = _tool_name(tool)
        registered = TOOL_SPECS.get(tool_name)
        if registered is not None and _TIER_ORDER[registered.action_risk_tier] > ceiling:
            raise SubagentPolicyError(
                f"subagent {name!r} 의 도구 {tool_name!r} 는 "
                f"{registered.action_risk_tier.value} 라서 부모 도구의 최고 등급을 넘는다 "
                "- 하위 에이전트는 부모 권한을 넘지 못한다"
            )


def _tool_name(tool: Any) -> str:
    return str(getattr(tool, "name", None) or tool)
