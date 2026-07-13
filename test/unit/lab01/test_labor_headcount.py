from __future__ import annotations

from datetime import date

import pytest
from src.domain.errors import InsufficientInputError
from src.domain.services.labor_headcount import determine_regular_headcount


def test_regular_headcount_uses_worker_days_over_operating_days():
    result = determine_regular_headcount(
        {
            date(2026, 6, 1): {"a", "b", "c", "d", "e"},
            date(2026, 6, 2): {"a", "b", "c", "d"},
            date(2026, 6, 3): {"a", "b", "c", "d", "e", "f"},
        }
    )

    assert result.average_workers == 5.0
    assert result.operating_days == 3
    assert result.days_below_threshold == 1
    assert result.five_plus_applicable is True


def test_half_or_more_days_below_five_overrides_average():
    result = determine_regular_headcount(
        {
            date(2026, 6, 1): {"a", "b", "c", "d"},
            date(2026, 6, 2): {"a", "b", "c", "d", "e", "f", "g", "h"},
        }
    )

    assert result.average_workers == 6.0
    assert result.days_below_threshold == 1
    assert result.five_plus_applicable is False


def test_regular_headcount_requires_operating_day_evidence():
    with pytest.raises(InsufficientInputError):
        determine_regular_headcount({})
