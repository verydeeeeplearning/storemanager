"""Measurement summaries with a fixed minimum and explicit cold-start split."""

import math
import statistics
from collections.abc import Sequence


def summarize(samples: Sequence[float], *, minimum: int = 20) -> dict[str, float | int]:
    """Use nearest rank ceil(0.95 * n), not an interpolated percentile."""
    if type(minimum) is not int or minimum < 20:
        raise ValueError("minimum must be at least 20")
    if len(samples) < minimum:
        raise ValueError(f"at least {minimum} samples are required")
    if any(
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value < 0
        for value in samples
    ):
        raise ValueError("samples must be finite nonnegative numbers")
    ordered = sorted(samples)
    return {
        "count": len(ordered),
        "median": statistics.median(ordered),
        "p95": ordered[math.ceil(0.95 * len(ordered)) - 1],
    }


def split_cold_start[T](runs: Sequence[T]) -> tuple[T, list[T]]:
    if not runs:
        raise ValueError("at least one run is required")
    return runs[0], list(runs[1:])
