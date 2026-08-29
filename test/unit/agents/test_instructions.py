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

#: 지시가 매핑된 capability. ✅ `exe01` 은 2026-08-26 에 합류했다(PLAN_58 Phase 6).
#:
#: 🔒 여기 이름을 더하는 것은 **자유 텍스트 ReAct 권한을 주는 것**이다. 그러니 함께
#:    움직여야 하는 것이 있다 — 카탈로그의 `decision_modes` 에 `bounded_inner_agent`.
#:    아래 `test_mapped_capability_declares_a_deep_agent_contract` 가 그것을 강제한다.
_MAPPED = {"mon03", "exe01"}


@pytest.mark.security
@pytest.mark.parametrize("capability", sorted(AGENT_RUN_CAPABILITY_IDS - _MAPPED))
def test_unmapped_agent_capabilities_stay_fail_closed(capability: str) -> None:
    """🚨 결정되지 않은 capability는 지시가 없다 — 지어낸 프롬프트로 돌지 않는다.

    남은 셋은 이유가 **서로 다르다**(`instructions.py` 머리말에 근거가 있다):

    · `peo02` — 문구는 있으나 **관측이 없다**. 근무 예정·출퇴근이 `/store/operations/`
      에 실려 있지 않아, 켜면 멀쩡히 출근한 직원에게 확인 요청이 나간다
    · `lab01` — 노무사 Ed25519 독립 검수 게이트(HUMAN_ACTIONS §11.2a). 계약을 바꾸면
      검수 대상 자체가 바뀐다
    · `peo01` — **영원히 제외**. F03 확정은 결정론 경로가 소유한다
    """
    assert instruction_for(capability) is None


def test_the_mapped_set_matches_what_the_module_actually_maps() -> None:
    """🔒 위 목록이 **낡는 것**을 막는다.

    `_MAPPED` 는 제외 목록이라, 실제로 매핑된 것이 늘어났는데 여기를 안 고치면 그
    capability 는 *"매핑 안 됨"* 으로 검사되며 **빨개진다** — 그것은 괜찮다. 반대로
    `_MAPPED` 만 늘리고 매핑을 안 하면 그 capability 는 **아무도 검사하지 않는다.**
    그 방향을 여기서 막는다([[register-gaps-as-sensors]]).
    """
    assert _MAPPED == set(mapped_capabilities()), (
        f"제외 목록 {sorted(_MAPPED)} 와 실제 매핑 {sorted(mapped_capabilities())} 가 다르다"
    )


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
