"""PLAN68 K06 (D68-18): what a deterministic recheck may do to a monitoring case."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from src.domain.entities.manager_case import CompletionContract
from src.domain.errors import InvalidValue
from src.domain.services.manager_recheck import (
    DATA_WAIT_RECHECK_INTERVAL,
    MAX_RECHECK_INTERVAL,
    MIN_RECHECK_INTERVAL,
    RecheckObservation,
    RecheckOutcomeKind,
    decide_recheck,
)

NOW = datetime(2026, 10, 4, 10, 0, tzinfo=UTC)
FACT = "result:margin_assessment"
PLAIN = CompletionContract(required_facts=frozenset({FACT}))
ATTESTED = CompletionContract(required_facts=frozenset({FACT}), human_attestation_required=True)


def _observe(**changes):
    values = dict(owner_access=True, stale=False, missing_inputs=(), result_fact=FACT)
    values.update(changes)
    return RecheckObservation(**values)


def _decide(observation, contract=PLAIN, **kwargs):
    values = dict(now=NOW, interval=timedelta(hours=4), rounds_done=0, max_rounds=10)
    values.update(kwargs)
    return decide_recheck(contract, observation, **values)


def test_lost_owner_access_hands_the_case_to_a_person_without_reading_more():
    outcome = _decide(_observe(owner_access=False, result_fact=None))
    assert outcome.kind is RecheckOutcomeKind.NEEDS_TAKEOVER
    assert outcome.reason_code == "owner_access_lost" and outcome.next_check_at is None


def test_stale_source_is_not_treated_as_checked():
    outcome = _decide(_observe(stale=True))
    assert outcome.kind is RecheckOutcomeKind.NEEDS_TAKEOVER
    assert outcome.reason_code == "source_stale"


def test_missing_inputs_keep_monitoring_and_schedule_the_next_round():
    outcome = _decide(_observe(missing_inputs=("input:cost",), result_fact=None))
    assert outcome.kind is RecheckOutcomeKind.KEEP_MONITORING
    assert outcome.reason_code == "evidence_required"
    assert outcome.next_check_at == NOW + timedelta(hours=4)


def test_complete_evidence_resolves_only_when_nothing_in_the_contract_is_unmet():
    resolved = _decide(_observe())
    assert resolved.kind is RecheckOutcomeKind.RESOLVE
    assert resolved.reason_code == "completion_met" and resolved.next_check_at is None
    waiting = _decide(_observe(), contract=ATTESTED)
    assert waiting.kind is RecheckOutcomeKind.KEEP_MONITORING
    assert waiting.reason_code == "completion_unmet"
    assert waiting.unmet == ("human_attestation",)


def test_a_complete_observation_of_a_different_fact_does_not_satisfy_the_contract():
    outcome = _decide(_observe(result_fact="result:grant_assessment"))
    assert outcome.kind is RecheckOutcomeKind.KEEP_MONITORING
    assert outcome.unmet == (f"fact:{FACT}",)


def test_an_empty_contract_or_a_disallowed_resolution_never_completes_the_case():
    from src.domain.value_objects.manager import CaseLifecycle

    empty = _decide(_observe(), contract=CompletionContract())
    assert empty.kind is RecheckOutcomeKind.KEEP_MONITORING
    assert empty.reason_code == "completion_undefined"
    closed = CompletionContract(
        required_facts=frozenset({FACT}),
        allowed_terminal_states=frozenset({CaseLifecycle.CANCELLED}),
    )
    blocked = _decide(_observe(), contract=closed)
    assert blocked.kind is RecheckOutcomeKind.KEEP_MONITORING
    assert blocked.reason_code == "completion_not_allowed"


def test_rounds_are_finite_and_end_with_a_person_not_with_failure():
    outcome = _decide(_observe(missing_inputs=("input:cost",), result_fact=None), rounds_done=10)
    assert outcome.kind is RecheckOutcomeKind.NEEDS_TAKEOVER
    assert outcome.reason_code == "recheck_limit"
    assert all(kind.value != "failed" for kind in RecheckOutcomeKind)


@pytest.mark.parametrize(
    ("interval", "expected"),
    [
        (timedelta(seconds=30), MIN_RECHECK_INTERVAL),
        (timedelta(days=60), MAX_RECHECK_INTERVAL),
        (timedelta(hours=6), timedelta(hours=6)),
    ],
)
def test_the_next_round_interval_is_bounded(interval, expected):
    outcome = _decide(_observe(missing_inputs=("input:cost",), result_fact=None), interval=interval)
    assert outcome.next_check_at == NOW + expected


def test_inputs_are_validated():
    with pytest.raises(InvalidValue):
        _decide(_observe(), now=NOW.replace(tzinfo=None))
    with pytest.raises(InvalidValue):
        _decide(_observe(), max_rounds=0)
    with pytest.raises(InvalidValue):
        _decide(_observe(), interval=3600)
    with pytest.raises(InvalidValue):
        RecheckObservation(owner_access=True, stale=False, missing_inputs=["x"], result_fact=None)
    with pytest.raises(InvalidValue):
        RecheckObservation(owner_access=True, stale=False, missing_inputs=(), result_fact="bad")


def test_a_failed_source_read_keeps_monitoring_and_is_not_a_result():
    # PLAN68 K07: a transient read failure is recorded and retried in the next round.
    outcome = _decide(_observe(read_failed=True, result_fact=None))
    assert outcome.kind is RecheckOutcomeKind.KEEP_MONITORING
    assert outcome.reason_code == "source_read_failed" and outcome.unmet == ()
    assert outcome.next_check_at == NOW + timedelta(hours=4)


def test_a_failed_read_still_counts_toward_the_round_limit():
    outcome = _decide(_observe(read_failed=True, result_fact=None), rounds_done=10)
    assert outcome.kind is RecheckOutcomeKind.NEEDS_TAKEOVER
    assert outcome.reason_code == "recheck_limit"


def test_a_failed_read_carries_no_source_facts():
    with pytest.raises(InvalidValue):
        _observe(read_failed=True)
    with pytest.raises(InvalidValue):
        _observe(read_failed=True, result_fact=None, missing_inputs=("input:cost",))
    with pytest.raises(InvalidValue):
        _observe(read_failed=1, result_fact=None)


def test_lost_access_wins_over_a_failed_read():
    outcome = _decide(_observe(owner_access=False, read_failed=True, result_fact=None))
    assert outcome.reason_code == "owner_access_lost"


def test_the_data_wait_interval_is_within_the_recheck_bounds():
    assert MIN_RECHECK_INTERVAL <= DATA_WAIT_RECHECK_INTERVAL <= MAX_RECHECK_INTERVAL
