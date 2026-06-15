"""제약 충족 Shift[] draft, 인력부족 시 미충족 슬롯 명시

PLAN: PLAN_05 Phase 3 · SPEC §14.2
수용 기준:
  - 제약 충족 Shift[] draft, 인력부족 시 미충족 슬롯 명시
  - 룰엔진 입력 부족 시 사람 요청(LLM 추정 금지)

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_05 Phase 3 · SPEC §14.2"),
]


def test_generate_schedule_constraints():
    # TODO(GREEN): 제약 충족 생성; 룰엔진 실패 → 사람요청 fallback
    raise AssertionError("RED 스텁 — PLAN_05 Phase 3 · SPEC §14.2 구현 후 활성")
