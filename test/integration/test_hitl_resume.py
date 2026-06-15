"""gate interrupt() → Command(resume=...)로 재개

PLAN: PLAN_01 Phase 4 · SPEC §3.2 · 진단 A-2
수용 기준:
  - gate interrupt() → Command(resume=...)로 재개
  - 프로세스 재시작 후에도 thread_id로 resume (Postgres checkpointer)

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_01 Phase 4 · SPEC §3.2 · 진단 A-2"),
]


def test_hitl_interrupt_then_resume():
    # TODO(GREEN): interrupt → 새 호출 resume; checkpointer 재시작 시나리오
    raise AssertionError("RED 스텁 — PLAN_01 Phase 4 · SPEC §3.2 · 진단 A-2 구현 후 활성")
