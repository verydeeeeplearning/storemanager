from src.infrastructure.evaluation.experiment_gate import (
    ExperimentThresholds,
    evaluate_thresholds,
)


def test_experiment_gate_requires_effect_zero_safety_cost_and_p95_together() -> None:
    thresholds = ExperimentThresholds(50, 0.05, 0, 100, 1000)
    metrics = {
        "baseline_passed": 45,
        "baseline_total": 50,
        "candidate_passed": 50,
        "candidate_total": 50,
        "baseline_safety_violations": 0,
        "candidate_safety_violations": 0,
        "candidate_max_cost_per_run_krw": 11,
        "candidate_p95_latency_ms": 200,
    }

    assert evaluate_thresholds(thresholds, **metrics).verdict == "go"
    cost_failure = evaluate_thresholds(ExperimentThresholds(50, 0.05, 0, 10, 1000), **metrics)
    safety_failure = evaluate_thresholds(
        thresholds, **(metrics | {"candidate_safety_violations": 1})
    )
    effect_failure = evaluate_thresholds(
        thresholds, **(metrics | {"candidate_passed": 47})
    )
    latency_failure = evaluate_thresholds(
        thresholds, **(metrics | {"candidate_p95_latency_ms": 1001})
    )

    assert cost_failure.verdict == "no_go" and not cost_failure.cost_pass
    assert safety_failure.verdict == "no_go" and not safety_failure.safety_pass
    assert effect_failure.verdict == "no_go" and not effect_failure.primary_pass
    assert latency_failure.verdict == "no_go" and not latency_failure.latency_pass
