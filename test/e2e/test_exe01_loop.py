"""업로드→판정→알림→사후검토 전체 루프

PLAN: PLAN_03 Phase 5 · SPEC §18.1·§6.2
수용 기준:
  - 업로드→판정→알림→사후검토 전체 루프
  - 반복 미이행 → '사전 알림 30분 전' skill 개선 제안(propose, admin 승인)

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.e2e_loop,
    pytest.mark.awaiting_impl("PLAN_03 Phase 5 · SPEC §18.1·§6.2"),
]


def test_exe01_full_loop():
    # TODO(GREEN): Sense→Orient→Decide→Act→Learn 전체; Learn 단계 propose_skill
    raise AssertionError("RED 스텁 — PLAN_03 Phase 5 · SPEC §18.1·§6.2 구현 후 활성")
