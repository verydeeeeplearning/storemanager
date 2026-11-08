"""Statistical contracts prevent small, invalid, or biased measurement reports."""

import math

import pytest
from summarize import split_cold_start, summarize


@pytest.mark.parametrize("size", [0, 1, 19])
def test_requires_at_least_twenty_samples(size):
    with pytest.raises(ValueError, match="20"):
        summarize([1.0] * size)


@pytest.mark.parametrize("bad", [-1, math.nan, math.inf, -math.inf, True, "1"])
def test_rejects_invalid_measurements(bad):
    with pytest.raises(ValueError):
        summarize([1.0] * 20 + [bad])


def test_known_median_and_nearest_rank_p95():
    assert summarize(list(range(1, 21))) == {"count": 20, "median": 10.5, "p95": 19}


def test_summary_does_not_reorder_input():
    samples = list(range(20, 0, -1))
    summarize(samples)
    assert samples == list(range(20, 0, -1))


def test_cold_start_is_separate_from_warm_samples():
    runs = [{"elapsed_ms": 1000}] + [{"elapsed_ms": number} for number in range(1, 21)]
    cold, warm = split_cold_start(runs)
    assert cold is runs[0]
    assert summarize([item["elapsed_ms"] for item in warm])["median"] == 10.5
    assert len(runs) == 21


def test_empty_runs_are_rejected():
    with pytest.raises(ValueError):
        split_cold_start([])
