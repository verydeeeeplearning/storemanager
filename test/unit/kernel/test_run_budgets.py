"""Runtime budget and termination controls.

PLAN: PLAN_01 P3/P4 · PLAN_26 runtime control knobs
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_01/26 runtime budget controls"),
]


def test_max_turns_and_step_budget_stop_agent_loop():
    raise AssertionError("RED 스텁 — max_turns/step_budget 종료 구현 후 활성")


def test_token_budget_and_wall_clock_timeout_record_termination_reason():
    raise AssertionError("RED 스텁 — token/wall-clock budget 종료 구현 후 활성")


def test_per_tool_timeout_degrades_or_fails_closed():
    raise AssertionError("RED 스텁 — per-tool timeout 정책 구현 후 활성")
