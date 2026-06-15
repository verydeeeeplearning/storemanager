"""grant_api_fetch → GrantCatalog 적재(전역 tenant_id NULL)

PLAN: PLAN_04 Phase 2
수용 기준:
  - grant_api_fetch → GrantCatalog 적재(전역 tenant_id NULL)
  - source_url·공고ID·추출일 저장, 중복 공고 idempotent

상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""
import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_04 Phase 2"),
]


def test_grant_ingest_global_idempotent():
    # TODO(GREEN): 기업마당 수집 → 전역 카탈로그; idempotent
    raise AssertionError("RED 스텁 — PLAN_04 Phase 2 구현 후 활성")
