"""Eval sampling and trace retention policy."""

import pytest
from src.domain.services.release_gates import retain_eval_sample

pytestmark = [pytest.mark.integration, pytest.mark.readiness]


def test_errors_high_cost_and_low_eval_are_retained_while_normal_runs_are_sampled():
    assert retain_eval_sample(errored=True, cost_krw=10, eval_score=0.99, sample_bucket=9)
    assert retain_eval_sample(errored=False, cost_krw=1_200, eval_score=0.99, sample_bucket=9)
    assert retain_eval_sample(errored=False, cost_krw=10, eval_score=0.5, sample_bucket=9)
    assert retain_eval_sample(errored=False, cost_krw=10, eval_score=0.99, sample_bucket=0)
    assert not retain_eval_sample(errored=False, cost_krw=10, eval_score=0.99, sample_bucket=9)
