"""매직링크 업로드 → manual_checks insert(tenant_id·store_id)

PLAN: PLAN_03 Phase 2 · SPEC §12.2
수용 기준:
  - 매직링크 업로드 → manual_checks insert(tenant_id·store_id)
  - 서버 captured_at·sha256·append-only, 변경 시도 거부

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_03 Phase 2 · SPEC §12.2"),
]


def test_manual_capture_integrity():
    # TODO(GREEN): 업로드 → insert; 타임스탬프/해시 무결성; append-only
    raise AssertionError("RED 스텁 — PLAN_03 Phase 2 · SPEC §12.2 구현 후 활성")
