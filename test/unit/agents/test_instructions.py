"""capability 지시 매핑 — Phase 3.3 제품 표면 센서.

PLAN: PLAN_45 Phase 3.3 · HUMAN_ACTIONS §11.2a

이 매핑이 매 tick 에이전트에게 실제로 가는 지시다. 여기서 고정하는 것은 **문구의 품질이
아니라 경계**다: 매핑되지 않은 capability가 조용히 돌지 않는 것, 그리고 매핑된 것이
capability 계약(`decision_modes`)과 어긋나지 않는 것.
"""

from __future__ import annotations

import pytest
from src.domain.services.capability_catalog import (
    AGENT_RUN_CAPABILITY_IDS,
    require_capability,
)
from src.infrastructure.agents.instructions import instruction_for, mapped_capabilities


@pytest.mark.security
@pytest.mark.parametrize("capability", sorted(AGENT_RUN_CAPABILITY_IDS - {"mon03"}))
def test_unmapped_agent_capabilities_stay_fail_closed(capability: str) -> None:
    """🚨 결정되지 않은 capability는 지시가 없다 — 지어낸 프롬프트로 돌지 않는다.

    `exe01`·`lab01`·`peo01`·`peo02`는 `outer_graph`·`typed_model`만 선언한다. 자유 텍스트
    ReAct로 옮기려면 capability 계약을 먼저 바꿔야 하고, `lab01`은 노무사 검수 게이트를
    건드린다(HUMAN_ACTIONS §11.2a).
    """
    assert instruction_for(capability) is None


def test_mapped_capability_declares_a_deep_agent_contract() -> None:
    """🔒 지시를 받은 capability는 **계약상 에이전트를 돌릴 수 있어야** 한다.

    매핑과 카탈로그가 어긋나면 계약에 없는 실행 모드가 조용히 도입된다.
    """
    for capability in mapped_capabilities():
        modes = set(require_capability(capability).decision_modes)
        assert modes & {"bounded_inner_agent", "async_deep_agent"}, (
            f"{capability}는 deep agent 계약을 선언하지 않았다: {sorted(modes)}"
        )


def test_every_mapped_capability_is_an_agent_run_capability() -> None:
    """agent-run이 아닌 capability에 지시를 달면 영원히 쓰이지 않는 죽은 문구가 된다."""
    assert mapped_capabilities() <= AGENT_RUN_CAPABILITY_IDS


def test_unknown_capability_is_not_mapped() -> None:
    assert instruction_for("does-not-exist") is None


def test_mon03_instruction_names_only_registered_tools() -> None:
    """지시가 없는 툴 이름을 부르면 모델이 존재하지 않는 툴을 호출하려 든다."""
    from src.infrastructure.agents.tools.retrieval import retrieval_tool_names
    from src.infrastructure.agents.tools.signal import EMIT_SIGNAL_TOOL

    text = instruction_for("mon03") or ""
    registered = retrieval_tool_names() | {EMIT_SIGNAL_TOOL, "draft"}
    words = (word.strip(".,") for word in text.split())
    named = {word for word in words if word.startswith(("retrieve_", "emit_"))}

    assert named, "지시가 툴을 하나도 지목하지 않는다"
    assert named <= registered, f"등록되지 않은 툴 이름: {sorted(named - registered)}"
