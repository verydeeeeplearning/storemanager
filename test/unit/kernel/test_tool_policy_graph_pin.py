"""티어가 요구하는 축만 요구한다 (PLAN_46 Phase 7.2, H-5=D).

**왜 티어별인가.** 그래프 실행이 아닌 호출(인입 워커·배치·직접 도구 호출·MCP)은
caller와 invocation은 진짜인데 **그래프 핀이 없다**. 게이트가 모든 티어에서 핀을
요구하면 그 호출들은 핀을 **지어내야** 통과한다 — 그것이 거짓 권위다.

그렇다고 아무 데서나 면제하면 안 된다. 경계는 위험도에 둔다:

| 티어 | 그래프 핀 | 근거 |
|---|---|---|
| R0·R1 | 없어도 된다 | 조회·순수계산. 되돌릴 것이 없다 |
| R2+ | **필수** | 외부효과·제안·집행. "어느 그래프가 시켰나"에 답이 없으면 추적이 끊긴다 |

`executable_digest`는 티어와 무관하게 항상 실값이다 — 어느 이미지가 돌았는지는
언제나 알 수 있다(`test_identity_axes.py` 참조).

**공허한 일치 금지.** 지어낸 신원과 지어낸 정책이 서로 같으면 검사는 통과하지만
아무것도 증명하지 못한다. 실측으로 그 상태였다 — OKF vision 경로가 신원과 정책 양쪽에
`"pv1"`/`"mp1"`을 심어 게이트웨이 버전 검사가 공허하게 통과했다(2026-08-15).
그래서 마지막 테스트가 **권위를 지닌 정책은 부재 선언을 담을 수 없다**를 못박는다.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from src.domain.interfaces.ports import UNPINNED_NO_GRAPH, ActionRiskTier
from src.infrastructure.kernel.policy_hook import (
    TOOL_SPECS,
    StaticToolPolicyGateway,
)
from test.builders import make_identity, make_policy, make_tool_call


def _unpinned(identity):
    return replace(
        identity,
        graph_version=UNPINNED_NO_GRAPH,
        prompt_version=UNPINNED_NO_GRAPH,
        agent_version=UNPINNED_NO_GRAPH,
    )


# ⚠️ 스키마를 만족시키는 인자를 준다. 안 주면 게이트가 **스키마 때문에** 거부하고,
#    그러면 "핀 때문에 막혔다"를 증명하지 못한다 — RED 첫 실행에서 실제로 그랬다.
_VALID_ARGUMENTS = {
    "emit_signal": {
        "judgment_type": "obligation",
        "criterion_source": "criteria:v1",
        "claim": "신고 기한이 지났습니다",
        "evidence": [],
        "impact_score": 0.5,
    },
}


def _call(tool_name: str, *, identity=None):
    spec = TOOL_SPECS[tool_name]
    return make_tool_call(
        tool_name,
        category=spec.category,
        tier=spec.action_risk_tier,
        identity=identity or make_identity(),
        args_schema_ref=spec.args_schema_ref,
        input_schema_hash=spec.input_schema_hash,
        arguments=_VALID_ARGUMENTS.get(tool_name, {}),
    )


def _policy(tool_name: str):
    spec = TOOL_SPECS[tool_name]
    return make_policy(allowed_tools={tool_name: spec.action_risk_tier.value})


@pytest.mark.parametrize("tool_name", ["state_query", "retrieve_case_history"])
def test_low_tier_tools_run_without_a_graph_pin(tool_name: str) -> None:
    """🔑 R0/R1은 그래프 핀 없이 지난다 — 지어낼 이유가 사라진다.

    이것이 Phase 7의 목적이다. 면제가 없으면 조회 한 번을 위해 `"g1"`을 발명하게 되고,
    그 발명은 게이트에게 진짜 핀으로 보인다.
    """
    assert TOOL_SPECS[tool_name].action_risk_tier in (ActionRiskTier.R0, ActionRiskTier.R1)
    call = _call(tool_name, identity=_unpinned(make_identity()))
    decision = StaticToolPolicyGateway().authorize(call, _policy(tool_name))
    assert decision.kind != "DENY", (
        f"저위험 도구가 그래프 핀 부재로 거부됐습니다: {decision.reason}"
    )


@pytest.mark.security
@pytest.mark.parametrize("tool_name", ["emit_signal", "propose_manual"])
def test_high_tier_tools_require_a_real_graph_pin(tool_name: str) -> None:
    """🚨 R2+는 그래프 핀을 요구한다 — **정확한 사유로** 거부돼야 한다.

    ⚠️ `kind == "DENY"`만 보면 안 된다. 게이트는 다른 이유로도 거부하므로, 사유를
    고정하지 않으면 "핀 때문에 막혔다"를 증명하지 못한다(이번 PLAN에서 같은 함정에
    세 번 걸렸다 — M14·M17/M18).
    """
    assert TOOL_SPECS[tool_name].action_risk_tier not in (ActionRiskTier.R0, ActionRiskTier.R1)
    call = _call(tool_name, identity=_unpinned(make_identity()))
    decision = StaticToolPolicyGateway().authorize(call, _policy(tool_name))
    assert decision.kind == "DENY"
    assert "graph pin" in (decision.reason or ""), (
        f"거부됐지만 사유가 그래프 핀이 아닙니다: {decision.reason!r}"
    )


@pytest.mark.security
def test_a_pinned_identity_still_passes_at_high_tier() -> None:
    """🔒 면제 규칙이 **정상 경로를 막지 않는다**.

    위 테스트만 있으면 "R2+를 전부 거부"해도 통과한다. 반대 방향을 함께 고정한다.
    """
    call = _call("emit_signal")
    assert call.identity.pin.is_graph_pinned
    decision = StaticToolPolicyGateway().authorize(call, _policy("emit_signal"))
    assert "graph pin" not in (decision.reason or ""), (
        f"핀된 신원인데 핀 사유로 걸렸습니다: {decision.reason!r}"
    )


@pytest.mark.security
def test_a_half_pinned_identity_is_not_pinned() -> None:
    """🚨 반쪽 핀은 핀이 아니다.

    셋 중 하나만 부재를 선언해도 그래프를 특정할 수 없다. 섞여 있으면 어느 쪽을
    믿을지 알 수 없으므로 "핀됨"으로 읽어서는 안 된다.
    """
    half = replace(make_identity(), prompt_version=UNPINNED_NO_GRAPH)
    assert not half.pin.is_graph_pinned
    decision = StaticToolPolicyGateway().authorize(
        _call("emit_signal", identity=half), _policy("emit_signal")
    )
    assert decision.kind == "DENY"
    assert "graph pin" in (decision.reason or "")


@pytest.mark.security
def test_authority_bearing_policy_can_never_declare_its_pins_absent() -> None:
    """🚨 **공허한 일치 금지** — 권위를 지닌 정책은 부재를 선언할 수 없다.

    게이트웨이는 신원과 정책의 버전 핀이 **같은지**를 본다. 양쪽 모두
    `UNPINNED_NO_GRAPH`면 검사는 통과하지만 아무것도 증명하지 못한다.

    비-런타임 경로(OKF vision 등)는 tenant가 없어 애초에 권위가 없다 — 거기서
    검사가 공허한 것은 사실이고, 사실이면 그렇게 말하는 편이 낫다. 다만 **tenant가
    있는** 정책에서 그 일이 벌어지면 그것은 진짜 권위 경계가 뚫린 것이다.
    """
    policy = make_policy()
    assert policy.tenant_id, "이 테스트는 tenant를 지닌 정책을 전제한다"
    for field_name in ("policy_version", "tool_registry_version", "model_policy_version"):
        assert getattr(policy, field_name) != UNPINNED_NO_GRAPH, (
            f"권위를 지닌 정책의 {field_name}이 부재를 선언합니다 — "
            "신원 쪽도 부재면 검사가 공허하게 통과합니다."
        )
