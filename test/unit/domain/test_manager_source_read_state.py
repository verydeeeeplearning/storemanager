"""PLAN68 K07: each recheck round records how it read its source, not only what it found.

Coverage says how complete the data is. The read state says whether the round could read and
compare it. A failed read or a missing baseline must never count as 'no change'.
"""

from __future__ import annotations

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.manager_source_read_state import (
    SourceReadState,
    classify_source_read,
    counts_as_unchanged,
    source_digest,
)

A = source_digest({"finance.menu_costs": "w1", "finance.sales": "w2"})
B = source_digest({"finance.menu_costs": "w1", "finance.sales": "w3"})


def test_the_digest_is_order_free_and_value_bound():
    assert A == source_digest({"finance.sales": "w2", "finance.menu_costs": "w1"})
    assert A != B and len(A) == 64
    with pytest.raises(InvalidValue):
        source_digest({})
    with pytest.raises(InvalidValue):
        source_digest({"finance.sales": " "})


def test_a_failed_read_wins_over_everything_else():
    state = classify_source_read(read_failed=True, coverage=None, digest=None, previous_digest=A)
    assert state is SourceReadState.READ_FAILED


def test_stale_data_is_reported_as_stale():
    state = classify_source_read(read_failed=False, coverage="stale", digest=A, previous_digest=A)
    assert state is SourceReadState.STALE


def test_the_first_round_has_no_baseline():
    state = classify_source_read(
        read_failed=False, coverage="partial", digest=A, previous_digest=None
    )
    assert state is SourceReadState.NO_BASELINE


def test_same_digest_is_unchanged_and_a_new_one_is_changed():
    assert (
        classify_source_read(read_failed=False, coverage="partial", digest=A, previous_digest=A)
        is SourceReadState.UNCHANGED
    )
    assert (
        classify_source_read(read_failed=False, coverage="complete", digest=B, previous_digest=A)
        is SourceReadState.CHANGED
    )


def test_a_successful_read_must_carry_a_digest():
    with pytest.raises(InvalidValue):
        classify_source_read(read_failed=False, coverage="partial", digest=None, previous_digest=A)


def test_only_unchanged_counts_as_no_change():
    assert [s for s in SourceReadState if counts_as_unchanged(s)] == [SourceReadState.UNCHANGED]
    assert {s.value for s in SourceReadState} == {
        "read_unchanged",
        "read_changed",
        "read_failed",
        "stale",
        "no_baseline",
    }
