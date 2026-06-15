"""입력→계산→경보

PLAN: PLAN_05B Phase 4 · SPEC §7.6
수용 기준:
  - 입력→계산→경보
  - 순마진 악화 → 연계 신호(telemetry) 발행(인텔리전스/성장 입력)

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.e2e_loop,
    pytest.mark.awaiting_impl("PLAN_05B Phase 4 · SPEC §7.6"),
]


def test_mon02_loop_linkage_signal():
    # TODO(GREEN): 전체 흐름 + 연계 신호 telemetry 발행
    raise AssertionError("RED 스텁 — PLAN_05B Phase 4 · SPEC §7.6 구현 후 활성")
