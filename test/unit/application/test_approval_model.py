"""agent graph는 ApprovalRequest만 생성(제안자·사유·diff·target·required_role·idempotency_key)

PLAN: PLAN_01 Phase 5 · 진단 S3
수용 기준:
  - agent graph는 ApprovalRequest만 생성(제안자·사유·diff·target·required_role·idempotency_key)
  - 별도 admin 세션 승인 → server-side commit

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_01 Phase 5 · 진단 S3"),
]


def test_agent_creates_request_admin_commits():
    # TODO(GREEN): agent는 stage만, 별도 admin actor가 approve → committed
    raise AssertionError("RED 스텁 — PLAN_01 Phase 5 · 진단 S3 구현 후 활성")
