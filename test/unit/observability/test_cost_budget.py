"""Token and cost budget observability.

PLAN: PLAN_26 runtime control knobs
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.awaiting_impl("PLAN_26 cost budget observability"),
]


def test_token_budget_debits_parent_and_child_runs():
    raise AssertionError("RED 스텁 — token budget ledger 구현 후 활성")
