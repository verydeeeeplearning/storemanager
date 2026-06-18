"""Cross-tenant isolation surfaces beyond database rows.

PLAN: PLAN_26 isolation surfaces
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.security,
    pytest.mark.awaiting_impl("PLAN_26 isolation surfaces"),
]


def test_storage_okf_search_cache_queue_trace_eval_budget_are_tenant_scoped():
    raise AssertionError("RED 스텁 — non-DB isolation surfaces 구현 후 활성")
