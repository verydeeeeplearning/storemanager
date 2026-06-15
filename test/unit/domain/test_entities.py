"""Tenant/Store/User/Actor/PendingWrite/ApprovalRequest/AuditLog/AutonomyState 생성·불변식

PLAN: PLAN_01 Phase 1 · SPEC §2
수용 기준:
  - Tenant/Store/User/Actor/PendingWrite/ApprovalRequest/AuditLog/AutonomyState 생성·불변식
  - User.role ∈ Role enum, Store는 tenant 종속

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_01 Phase 1 · SPEC §2"),
]


def test_domain_entities_invariants():
    # TODO(GREEN): 엔티티 생성 + 불변식(잘못된 role 거부 등) 검증
    raise AssertionError("RED 스텁 — PLAN_01 Phase 1 · SPEC §2 구현 후 활성")
