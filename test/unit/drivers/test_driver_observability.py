"""Driver observability contract.

PLAN: PLAN_02 Phase 1
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_02 driver observability"),
]


def test_driver_records_timeout_retry_raw_normalized_refs_and_trace_ids():
    raise AssertionError("RED 스텁 — driver observability 구현 후 활성")
