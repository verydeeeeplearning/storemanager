"""Mobile-web upload driver contract.

PLAN: PLAN_02 Phase 2 · PLAN_03 EXE-01
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_02 upload driver"),
]


def test_magiclink_upload_stores_tenant_prefixed_append_only_object():
    raise AssertionError("RED 스텁 — upload driver 구현 후 활성")
