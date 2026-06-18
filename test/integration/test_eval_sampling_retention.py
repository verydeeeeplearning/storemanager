"""Eval sampling and trace retention policy.

PLAN: PLAN_26 observability/readiness
상태: RED 스텁 — awaiting_impl 마커로 자동 skip. src/ 구현(GREEN) 시 마커 제거 후 본문 채움.
"""

import pytest

pytestmark = [
    pytest.mark.integration,
    pytest.mark.awaiting_impl("PLAN_26 eval sampling retention"),
]


def test_errors_high_cost_and_low_eval_are_retained_while_normal_runs_are_sampled():
    raise AssertionError("RED 스텁 — eval sampling retention 구현 후 활성")
