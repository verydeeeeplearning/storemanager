"""Manual(space×slot×checklist), ChecklistItem

PLAN: PLAN_03 Phase 1 · SPEC §12.2
수용 기준:
  - Manual(space×slot×checklist), ChecklistItem
  - 이행판정 규칙(완료/미완료/invalid)

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_03 Phase 1 · SPEC §12.2"),
]


def test_manual_domain_and_eval_rules():
    # TODO(GREEN): Manual 도메인 + 판정 규칙(결정적)
    raise AssertionError("RED 스텁 — PLAN_03 Phase 1 · SPEC §12.2 구현 후 활성")
