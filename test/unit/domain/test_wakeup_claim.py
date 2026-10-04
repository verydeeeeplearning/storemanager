"""PLAN68 K06: one due wakeup occurrence is claimed by one worker and linked to one run."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from src.domain.entities.wakeup_claim import (
    MAX_CLAIM_LEASE_SECONDS,
    WakeupClaimStatus,
    claim_wakeup,
    complete_claim,
    hold_claim_for_attention,
    link_claim_run,
    release_claim,
)
from src.domain.entities.wakeup_commitment import (
    CASE_MONITORING_RECHECK,
    WakeupSubjectKind,
    cancel_wakeup,
    schedule_wakeup,
)
from src.domain.errors import IllegalTransition, InvalidValue

TENANT = "11111111-1111-1111-1111-111111111111"
STORE = "22222222-2222-4222-8222-222222222222"
CASE = "33333333-3333-4333-8333-333333333333"
RUN = "55555555-5555-4555-8555-555555555555"
CREATED = datetime(2026, 10, 4, 6, 0, tzinfo=UTC)
DUE = CREATED + timedelta(hours=4)


def _commitment():
    return schedule_wakeup(
        current=None,
        tenant_id=TENANT,
        commitment_id="44444444-4444-4444-8444-444444444441",
        subject_kind=WakeupSubjectKind.MANAGER_CASE,
        subject_id=CASE,
        store_id=STORE,
        purpose=CASE_MONITORING_RECHECK,
        due_at=DUE,
        recurrence_seconds=None,
        source_ref="case-event:1",
        reason_code="owner_resumed",
        created_by="actor-1",
        now=CREATED,
    ).commitment


def _claim(owner="tick-a:1", now=DUE, **kwargs):
    return claim_wakeup(None, _commitment(), owner=owner, now=now, lease_seconds=60, **kwargs)


def test_first_claim_of_a_due_commitment_starts_generation_one():
    claim = _claim()
    assert claim.status is WakeupClaimStatus.CLAIMED
    assert (claim.claim_generation, claim.attempts) == (1, 1)
    assert claim.lease_owner == "tick-a:1" and claim.lease_until == DUE + timedelta(seconds=60)
    assert claim.run_id is None and claim.commitment_id == _commitment().commitment_id


def test_a_commitment_that_is_not_due_or_not_active_cannot_be_claimed():
    with pytest.raises(IllegalTransition):
        _claim(now=DUE - timedelta(seconds=1))
    cancelled = cancel_wakeup(_commitment(), reason_code="owner_stopped", now=CREATED)
    with pytest.raises(IllegalTransition):
        claim_wakeup(None, cancelled, owner="tick-a:1", now=DUE, lease_seconds=60)


def test_a_live_lease_blocks_a_second_worker_and_an_expired_one_is_reclaimed():
    first = _claim()
    with pytest.raises(IllegalTransition):
        claim_wakeup(first, _commitment(), owner="tick-b:2", now=DUE, lease_seconds=60)
    later = DUE + timedelta(seconds=61)
    second = claim_wakeup(first, _commitment(), owner="tick-b:2", now=later, lease_seconds=60)
    assert (second.claim_generation, second.attempts, second.lease_owner) == (2, 2, "tick-b:2")


def test_attempts_run_out_into_attention_instead_of_another_claim():
    claim = _claim(max_attempts=2)
    later = DUE + timedelta(minutes=2)
    claim = claim_wakeup(
        claim, _commitment(), owner="tick-b:2", now=later, lease_seconds=60, max_attempts=2
    )
    last = claim_wakeup(
        claim,
        _commitment(),
        owner="tick-c:3",
        now=later + timedelta(minutes=2),
        lease_seconds=60,
        max_attempts=2,
    )
    assert last.status is WakeupClaimStatus.ATTENTION
    assert last.error_code == "attempt_limit" and last.lease_owner is None
    assert last.claim_generation == claim.claim_generation, "attention is not a new claim"


def test_linking_needs_the_live_owner_and_generation_and_keeps_the_run():
    claim = _claim()
    with pytest.raises(IllegalTransition):
        link_claim_run(claim, owner="tick-b:2", generation=1, run_id=RUN, now=DUE)
    with pytest.raises(IllegalTransition):
        link_claim_run(claim, owner="tick-a:1", generation=2, run_id=RUN, now=DUE)
    with pytest.raises(IllegalTransition):
        link_claim_run(
            claim, owner="tick-a:1", generation=1, run_id=RUN, now=DUE + timedelta(minutes=2)
        )
    linked = link_claim_run(claim, owner="tick-a:1", generation=1, run_id=RUN, now=DUE)
    assert linked.status is WakeupClaimStatus.LINKED and linked.run_id == RUN
    assert linked.lease_owner is None and linked.lease_until is None


def test_a_linked_claim_is_owned_by_its_run_and_is_never_reclaimed():
    linked = link_claim_run(_claim(), owner="tick-a:1", generation=1, run_id=RUN, now=DUE)
    with pytest.raises(IllegalTransition):
        claim_wakeup(
            linked, _commitment(), owner="tick-b:2", now=DUE + timedelta(hours=1), lease_seconds=60
        )


def test_a_released_claim_is_due_again_at_once_and_keeps_its_attempt_count():
    claim = _claim()
    released = release_claim(
        claim, owner="tick-a:1", generation=1, error_code="run_unavailable", now=DUE
    )
    assert released.status is WakeupClaimStatus.CLAIMED and released.lease_until == DUE
    assert released.error_code == "run_unavailable" and released.attempts == 1
    again = claim_wakeup(released, _commitment(), owner="tick-b:2", now=DUE, lease_seconds=60)
    assert again.claim_generation == 2


def test_only_the_linked_run_completes_the_claim():
    linked = link_claim_run(_claim(), owner="tick-a:1", generation=1, run_id=RUN, now=DUE)
    with pytest.raises(IllegalTransition):
        complete_claim(linked, run_id="66666666-6666-4666-8666-666666666666")
    done = complete_claim(linked, run_id=RUN)
    assert done.status is WakeupClaimStatus.DONE
    with pytest.raises(IllegalTransition):
        complete_claim(done, run_id=RUN)
    with pytest.raises(IllegalTransition):
        complete_claim(_claim(), run_id=RUN)


def test_attention_closes_an_open_claim_with_a_reason():
    held = hold_claim_for_attention(_claim(), error_code="owner_access_lost")
    assert held.status is WakeupClaimStatus.ATTENTION and held.error_code == "owner_access_lost"
    with pytest.raises(IllegalTransition):
        hold_claim_for_attention(held, error_code="run_failed")
    with pytest.raises(InvalidValue):
        hold_claim_for_attention(_claim(), error_code="Bad Code")


def test_lease_bounds_and_aware_times_are_enforced():
    with pytest.raises(InvalidValue):
        _claim(now=DUE.replace(tzinfo=None))
    with pytest.raises(InvalidValue):
        claim_wakeup(
            None,
            _commitment(),
            owner="tick-a:1",
            now=DUE,
            lease_seconds=MAX_CLAIM_LEASE_SECONDS + 1,
        )
    with pytest.raises(InvalidValue):
        claim_wakeup(None, _commitment(), owner=" ", now=DUE, lease_seconds=60)
    with pytest.raises(InvalidValue):
        replace(_claim(), claim_generation=0)
    with pytest.raises(InvalidValue):
        replace(_claim(), run_id=RUN)  # a claimed claim has not reached its run yet
