"""GUC(app.tenant_id) 미설정 시 0행

PLAN: PLAN_01 Phase 2 · 진단 D-4
수용 기준:
  - GUC(app.tenant_id) 미설정 시 0행
  - service-role 경로는 명시 scope 강제 + audit

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.security,
    pytest.mark.awaiting_impl("PLAN_01 Phase 2 · 진단 D-4"),
]


def test_cross_tenant_guc_and_service_role():
    # TODO(GREEN): GUC 없음 → 0행; worker service-role 명시 scope 주입
    raise AssertionError("RED 스텁 — PLAN_01 Phase 2 · 진단 D-4 구현 후 활성")
