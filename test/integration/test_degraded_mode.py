"""Fallback/degraded/explicit-failure runtime paths."""

import pytest
from src.domain.interfaces.ports import TerminationReason
from src.domain.services.release_gates import runtime_failure_path

pytestmark = [pytest.mark.integration]


def test_driver_or_model_failure_moves_to_fallback_degraded_or_explicit_failure():
    degraded = runtime_failure_path(driver_failed=True, fallback_ref="cache:grant-feed")
    failed = runtime_failure_path(model_failed=True)

    assert degraded == {
        "decision": "degrade",
        "degraded": True,
        "termination_reason": None,
    }
    assert failed == {
        "decision": "fail",
        "degraded": False,
        "termination_reason": TerminationReason.FAILED,
    }
