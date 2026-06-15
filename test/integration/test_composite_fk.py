"""타 테넌트 store_id로 row 삽입 시 (tenant_id,store_id) 복합 FK 거부

PLAN: PLAN_01 Phase 2 · SPEC §7.1 · 진단 #10
수용 기준:
  - 타 테넌트 store_id로 row 삽입 시 (tenant_id,store_id) 복합 FK 거부

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_01 Phase 2 · SPEC §7.1 · 진단 #10"),
]


def test_composite_fk_rejects_foreign_store():
    # TODO(GREEN): 다른 테넌트의 store_id 참조 insert → IntegrityError
    raise AssertionError("RED 스텁 — PLAN_01 Phase 2 · SPEC §7.1 · 진단 #10 구현 후 활성")
