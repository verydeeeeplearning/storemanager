"""SLO readiness threshold checks."""

import pytest
from src.domain.services.observability import (
    SLO_REQUIRED_METRICS,
    evaluate_slo_readiness,
)

pytestmark = [pytest.mark.readiness]


def test_slo_thresholds_cover_latency_error_degraded_mode_cost_and_quality():
    thresholds = {
        "ttft_ms": 1200,
        "error_rate": 0.01,
        "degraded_mode_rate": 0.15,
        "total_cost_krw": 500,
        "success_rate": 0.98,
        "hallucination_rate": 0.01,
    }

    assert set(thresholds) == set(SLO_REQUIRED_METRICS)
    assert (
        evaluate_slo_readiness(
            {
                "ttft_ms": 900,
                "error_rate": 0.0,
                "degraded_mode_rate": 0.02,
                "total_cost_krw": 350,
                "success_rate": 0.99,
                "hallucination_rate": 0.0,
            },
            thresholds,
        )["ready"]
        is True
    )

    failed = evaluate_slo_readiness(
        {
            "ttft_ms": 1500,
            "error_rate": 0.02,
            "degraded_mode_rate": 0.16,
            "total_cost_krw": 350,
            "success_rate": 0.99,
            "hallucination_rate": 0.02,
        },
        thresholds,
    )
    assert failed["ready"] is False
    assert failed["checks"]["ttft_ms"] is False
    assert failed["checks"]["error_rate"] is False
    assert failed["checks"]["degraded_mode_rate"] is False
    assert failed["checks"]["hallucination_rate"] is False
