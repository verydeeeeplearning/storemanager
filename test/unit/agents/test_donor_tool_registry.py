"""도너 도구가 canonical 레지스트리 안에 있는가 (PLAN_46 Phase 7.4).

**갭.** `subagent_authority.py`가 스스로 기록한 것: 도너 도구는 canonical 레지스트리
**밖**이라 R-tier·quota·감사가 붙지 않는다(착수 시점 실측: `web_search`만 등록).
권위는 접합부와 도너 `ReviewGate`가 잡았지만, 그것은 **이름 기반 방어선 하나**다.

레지스트리에 등재하면 세 가지가 달라진다:

1. `seal_subagent`가 tier를 **볼 수 있게** 된다 — 지금은 spec이 없어 조용히 통과한다
2. 위임 상한(R1)이 이름이 아니라 **티어**로 강제된다 — 방어선이 둘이 된다
3. quota·`tool_audit_sink`가 붙을 자리가 생긴다

**티어 배정(H-13, 사람 판정 2026-08-15)**: retrieval 5종 = R0 · draft = R1 ·
emit_signal = R2. emit_signal에 **이중 승인은 걸지 않는다** — `ReviewGate`가 이미
게이트하므로 HITL을 겹치면 승인이 두 번 필요해진다(설계서 7B).

🔑 **스키마는 비어 있다 — 의도된 것이다.** 조회 툴의 LangChain 시그니처에는
`store_id`가 있지만, 그것은 모델 인자가 아니라 **주입된 권위**다
(`TenantScopeMiddleware._with_scope`가 무조건 덮어쓴다 — 실측). Store OS는
`store_id`를 `_RESERVED_AUTHORITY_ARGUMENTS`로 못박아 두었으므로, 스키마에 실으면
"모델이 준 매장을 권위로 인정한다"고 선언하는 셈이 된다. 빈 스키마가 사실이다.
"""

from __future__ import annotations

import pytest
from src.domain.interfaces.ports import ActionRiskTier
from src.infrastructure.agents.apps import patrol_tools
from src.infrastructure.agents.config.container import build_container
from src.infrastructure.agents.subagent_authority import EFFECT_BEARING_TOOLS
from src.infrastructure.kernel.policy_hook import (
    _RESERVED_AUTHORITY_ARGUMENTS,
    TOOL_SPECS,
)

# H-13 배정표. 이 표가 곧 계약이다 — 바꾸려면 사람 판정이 필요하다.
_EXPECTED_TIERS = {
    "retrieve_store_profile": ActionRiskTier.R0,
    "retrieve_criteria": ActionRiskTier.R0,
    "retrieve_owner_operations": ActionRiskTier.R0,
    "retrieve_case_history": ActionRiskTier.R0,
    "retrieve_external_notice": ActionRiskTier.R0,
    "draft": ActionRiskTier.R1,
    "emit_signal": ActionRiskTier.R2,
}


def _reachable_tool_names() -> set[str]:
    """production에서 실제로 모델에게 노출되는 도너 도구."""
    return {tool.name for tool in patrol_tools(build_container())}


def test_every_reachable_donor_tool_has_a_canonical_spec() -> None:
    """🚨 모델에게 노출되는 도구는 canonical spec을 갖는다.

    spec이 없으면 `seal_subagent`가 tier를 **모른 채 통과**시킨다. 그 상태에서는
    "subagent 상한 R1"이 도너 도구에 대해 아무 의미가 없다.
    """
    unregistered = sorted(_reachable_tool_names() - set(TOOL_SPECS))
    assert unregistered == [], (
        f"canonical 레지스트리 밖에서 모델에게 노출되는 도구입니다: {unregistered}. "
        "R-tier·quota·감사가 붙지 않습니다 — TOOL_SPECS에 등재하십시오."
    )


def test_donor_tool_tiers_match_the_human_decision() -> None:
    """🔒 티어 배정표(H-13)는 사람 판정이다. 코드가 조용히 바꾸지 못한다.

    티어가 낮아지면 subagent 위임 상한과 승인 요구가 함께 느슨해진다 —
    한 글자 수정이 권위 경계를 옮긴다.
    """
    actual = {
        name: TOOL_SPECS[name].action_risk_tier for name in _EXPECTED_TIERS if name in TOOL_SPECS
    }
    assert actual == _EXPECTED_TIERS, (
        "도너 도구의 R-tier가 사람 판정(H-13)과 다릅니다. "
        "티어 변경은 PLAN_46 사람 결정 표를 함께 고쳐야 합니다."
    )


@pytest.mark.security
def test_donor_tool_schemas_never_accept_injected_authority() -> None:
    """🚨 주입되는 권위(`store_id` 등)를 **모델 인자로 선언하지 않는다**.

    조회 툴의 LangChain 시그니처에는 `store_id`가 있지만 미들웨어가 무조건 덮어쓴다.
    canonical 스키마에 실으면 "모델이 준 매장이 유효하다"고 선언하는 것이고,
    그 순간 `_RESERVED_AUTHORITY_ARGUMENTS`가 지키던 경계가 스스로 뚫린다.
    """
    for name in _EXPECTED_TIERS:
        spec = TOOL_SPECS.get(name)
        if spec is None:
            continue
        declared = set(spec.arguments_schema.get("properties", {}))
        leaked = sorted(declared & _RESERVED_AUTHORITY_ARGUMENTS)
        assert leaked == [], (
            f"{name}의 canonical 스키마가 주입 권위를 모델 인자로 선언합니다: {leaked}. "
            "스코프는 미들웨어가 주입합니다 — 모델이 주는 값이 아닙니다."
        )


@pytest.mark.security
def test_emit_signal_stays_above_the_subagent_delegation_ceiling() -> None:
    """🔒 `emit_signal`은 subagent에게 내려가지 않는다.

    예전에는 손으로 적은 이름 목록(`EFFECT_BEARING_TOOLS`)이 첫째 방어선이었다. 그 목록은 이제
    외부 효과 등록부에서 파생된다(PLAN_70 Phase 4.12). `emit_signal` 은 점주에게 가는 앱 안
    알림이라 효과 종류가 '없음'이므로 파생 목록에 없고, **티어 상한(R1)이 막는다.** 그래서 이
    시험은 티어가 R2로 남아 있는지와, 봉인이 실제로 거부하는지를 함께 본다. 한쪽을 지우는
    실수가 다른 쪽에 걸린다.
    """
    from src.domain.errors import SubagentPolicyError
    from src.infrastructure.agents.subagent_authority import seal_subagent

    assert "emit_signal" not in EFFECT_BEARING_TOOLS, (
        "emit_signal 의 효과 종류가 바뀌었다 - 4.0 결정(받는 사람 기준)을 확인한다"
    )
    spec = TOOL_SPECS.get("emit_signal")
    assert spec is not None, "emit_signal이 레지스트리에 없어 티어 방어선이 없습니다"
    assert spec.action_risk_tier is ActionRiskTier.R2, (
        "emit_signal이 R1 이하로 내려가면 subagent 위임 상한을 통과합니다 — "
        "외부효과 도구가 자식에게 내려갑니다."
    )

    class _Tool:
        name = "emit_signal"

    with pytest.raises(SubagentPolicyError, match="emit_signal"):
        seal_subagent({"name": "x", "tools": [_Tool()]})
