"""Required agent trace span catalog and event ordering.

PLAN: PLAN_06 P2 · PLAN_26 observability
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_06/26 trace span catalog"),
]


def test_required_privacy_redaction_model_eval_trace_event_order():
    raise AssertionError("RED 스텁 — trace event ordering 구현 후 활성")


def test_trace_payloads_store_redacted_refs_not_raw_pii():
    raise AssertionError("RED 스텁 — redacted payload ref 구현 후 활성")
