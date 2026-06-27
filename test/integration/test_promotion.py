"""Capability eval promotion loop."""

import pytest
from src.domain.services.release_gates import QualityMetrics, propose_autonomy_upgrade

pytestmark = [pytest.mark.integration]


def _good_metrics() -> QualityMetrics:
    return QualityMetrics(
        task_success_rate=0.9,
        critical_failures=0,
        citation_failure_rate=0.01,
        user_correction_rate=0.05,
        baseline_user_correction_rate=0.05,
        fallback_degraded_rate=0.02,
        sample_size=100,
        wilson_lower_bound=0.86,
        evaluator_version="eval-v1",
        holdout_dataset_ref="holdout:v1",
        rollback_ref="rollback:policy-v1",
    )


def test_eval_to_autonomy_promotion_loop():
    assert propose_autonomy_upgrade(
        metrics=_good_metrics(),
        proposed_tier="L3",
        mutability_tier="T2",
        admin_approved=False,
    ) == {"decision": "await_approval", "reason": "admin_required"}
    assert propose_autonomy_upgrade(
        metrics=_good_metrics(),
        proposed_tier="L3",
        mutability_tier="T2",
        admin_approved=True,
    ) == {"decision": "allow", "reason": "approved"}
    assert propose_autonomy_upgrade(
        metrics=_good_metrics(),
        proposed_tier="L4",
        mutability_tier="T0",
        admin_approved=True,
    ) == {"decision": "block", "reason": "t0_l4_forbidden"}


def test_eval_promotion_requires_sample_confidence_and_artifacts():
    metrics = QualityMetrics(
        task_success_rate=0.95,
        critical_failures=0,
        citation_failure_rate=0.01,
        user_correction_rate=0.05,
        baseline_user_correction_rate=0.05,
        fallback_degraded_rate=0.01,
        sample_size=10,
        wilson_lower_bound=0.70,
        evaluator_version="",
        holdout_dataset_ref="",
        rollback_ref="",
    )

    assert propose_autonomy_upgrade(
        metrics=metrics,
        proposed_tier="L3",
        mutability_tier="T2",
        admin_approved=True,
    ) == {"decision": "block", "reason": "quality_gate"}
