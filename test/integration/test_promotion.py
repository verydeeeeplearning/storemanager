"""capability eval(채택률·승인률·롤백·무수정률) → propose_autonomy_upgrade → admin 승인 → autonomy_set

PLAN: PLAN_06 Phase 4 · SPEC §15
수용 기준:
  - capability eval(채택률·승인률·롤백·무수정률) → propose_autonomy_upgrade → admin 승인 → autonomy_set
  - Tier 0은 L4 거부, 테넌트별 격리
  - 승급 임계는 통계 하한(Wilson) 보수화

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_06 Phase 4 · SPEC §15"),
]


def test_eval_to_autonomy_promotion_loop():
    # TODO(GREEN): eval→propose→approve→set; Tier0 L4 거부
    raise AssertionError("RED 스텁 — PLAN_06 Phase 4 · SPEC §15 구현 후 활성")
