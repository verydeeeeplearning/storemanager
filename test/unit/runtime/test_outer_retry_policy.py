from dataclasses import replace

import pytest
from src.domain.interfaces.ports import RetryPolicy
from src.infrastructure.kernel.run_queue import PostgresRunQueue


@pytest.mark.parametrize(
    "policy",
    [
        RetryPolicy(max_retries=-1, backoff_ms=1000),
        RetryPolicy(max_retries=11, backoff_ms=1000),
        RetryPolicy(max_retries=True, backoff_ms=1000),
        RetryPolicy(max_retries=3, backoff_ms=0),
        RetryPolicy(max_retries=3, backoff_ms=300001),
        RetryPolicy(max_retries=3, backoff_ms=1000, backoff_multiplier=float("inf")),
        RetryPolicy(max_retries=3, backoff_ms=1000, backoff_multiplier=float("nan")),
        RetryPolicy(max_retries=3, backoff_ms=1000, retry_on=("policy_denied",)),
    ],
)
def test_outer_policy_rejects_unbounded_or_deterministic_retry(policy):
    with pytest.raises(ValueError):
        PostgresRunQueue(lambda: None, outer_retry_policy=policy)


def test_outer_policy_bounds_backoff_and_cannot_reset_count_from_error():
    from src.domain.interfaces.ports import FailureEnvelope
    from src.infrastructure.kernel.run_queue import failure_disposition

    policy = RetryPolicy(max_retries=3, backoff_ms=100000, backoff_multiplier=10)
    failure = FailureEnvelope("timeout", True, 999, False, None, None)
    first = failure_disposition(policy, failure, recorded_failures=0)
    assert (first.retry_count, first.delay_ms, first.terminal) == (1, 100000, False)
    second = failure_disposition(policy, failure, recorded_failures=1)
    assert (second.retry_count, second.delay_ms, second.terminal) == (2, 300000, False)
    exhausted = failure_disposition(policy, failure, recorded_failures=3)
    assert (exhausted.retry_count, exhausted.delay_ms, exhausted.terminal) == (4, 0, True)
    permanent = failure_disposition(policy, replace(failure, retryable=False), recorded_failures=0)
    assert permanent.terminal is True
