"""Quality readiness gates for eval-driven promotion and deployment."""

import pytest
from src.domain.services.release_gates import QualityMetrics, quality_gate

pytestmark = [pytest.mark.integration]


@pytest.mark.readiness
def test_quality_readiness_blocks_promotion_on_silent_wrong_answers():
    failed = quality_gate(
        QualityMetrics(
            task_success_rate=0.95,
            critical_failures=1,
            citation_failure_rate=0.01,
            user_correction_rate=0.05,
            baseline_user_correction_rate=0.05,
            fallback_degraded_rate=0.01,
        )
    )

    assert failed["ready"] is False
    assert failed["checks"]["critical_failures"] is False


def test_citation_or_user_correction_regression_blocks_deploy():
    failed = quality_gate(
        QualityMetrics(
            task_success_rate=0.95,
            critical_failures=0,
            citation_failure_rate=0.08,
            user_correction_rate=0.15,
            baseline_user_correction_rate=0.05,
            fallback_degraded_rate=0.01,
        )
    )
    passed = quality_gate(
        QualityMetrics(
            task_success_rate=0.90,
            critical_failures=0,
            citation_failure_rate=0.01,
            user_correction_rate=0.05,
            baseline_user_correction_rate=0.05,
            fallback_degraded_rate=0.01,
            sample_size=100,
            wilson_lower_bound=0.84,
            evaluator_version="eval-v1",
            holdout_dataset_ref="holdout:v1",
            rollback_ref="rollback:v1",
        )
    )

    assert failed["ready"] is False
    assert failed["checks"]["citation_failure"] is False
    assert failed["checks"]["user_correction"] is False
    assert passed["ready"] is True
