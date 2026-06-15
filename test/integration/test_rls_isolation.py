"""Tenant A 세션이 B의 store/sales/manual_checks/shifts row 조회·삽입·수정 불가

PLAN: PLAN_01 Phase 2 · SPEC §7.2
수용 기준:
  - Tenant A 세션이 B의 store/sales/manual_checks/shifts row 조회·삽입·수정 불가
  - USING + WITH CHECK 양쪽

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_01 Phase 2 · SPEC §7.2"),
]


def test_rls_blocks_cross_tenant():
    # TODO(GREEN): scope_a로 B tenant row 쿼리 → 0행; B로 insert → 거부
    raise AssertionError("RED 스텁 — PLAN_01 Phase 2 · SPEC §7.2 구현 후 활성")
