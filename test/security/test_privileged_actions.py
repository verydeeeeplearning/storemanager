"""R3/R4 privileged action safeguards.

PLAN: PLAN_01 P5 · PLAN_26 Tool 레지스트리 보강
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.security,
    pytest.mark.awaiting_impl("PLAN_01/26 privileged action safeguards"),
]


def test_r3_r4_action_requires_dry_run_approval_audit_and_compensation():
    raise AssertionError("RED 스텁 — privileged action gate 구현 후 활성")


def test_privileged_action_without_idempotency_is_denied():
    raise AssertionError("RED 스텁 — idempotency 없는 R3/R4 거부 구현 후 활성")
