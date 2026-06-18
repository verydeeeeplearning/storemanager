"""Trace schema contract.

PLAN: PLAN_26 observability
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_26 trace schema"),
]


def test_trace_span_schema_requires_identity_policy_and_redaction_refs():
    raise AssertionError("RED 스텁 — trace span schema 구현 후 활성")
