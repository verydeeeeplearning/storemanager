"""Q03: pre-handover admission survives restart without reopening the claim.

These pure contract tests do not prove SQL selection fairness or database fencing.
The corresponding PostgreSQL regressions must exercise those boundaries separately.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError, asdict, replace
from datetime import UTC, datetime, timedelta, timezone

import pytest
from src.domain.entities import wakeup_claim as contracts
from src.domain.errors import IllegalTransition, InvalidValue

TENANT = "11111111-1111-4111-8111-111111111111"
COMMITMENT = "22222222-2222-4222-8222-222222222222"
RUN = "33333333-3333-4333-8333-333333333333"
NOW = datetime(2026, 10, 5, 8, 0, tzinfo=UTC)


def _attention(*, run_id: str | None = RUN):
    return contracts.WakeupClaim(
        tenant_id=TENANT,
        commitment_id=COMMITMENT,
        status=contracts.WakeupClaimStatus.ATTENTION,
        claim_generation=3,
        attempts=3,
        lease_owner=None,
        lease_until=None,
        run_id=run_id,
        error_code="run_ended_unapplied" if run_id else "attempt_limit",
    )


def _policy(**changes):
    policy_type = getattr(contracts, "AttentionRecoveryPolicy", None)
    assert callable(policy_type), "Q03 requires an explicit bounded attention admission policy"
    return policy_type(**changes)


def _reserve(claim, *, now=NOW, policy=None):
    reserve = getattr(contracts, "reserve_attention_recovery", None)
    assert callable(reserve), "attention must reserve durable retry metadata before handover"
    return reserve(claim, now=now, policy=_policy() if policy is None else policy)


def test_legacy_attention_has_no_spent_handover_admissions():
    claim = _attention()
    assert getattr(claim, "attention_attempts", None) == 0
    assert getattr(claim, "attention_retry_at", "absent") is None


def test_default_policy_is_bounded_and_immutable():
    policy = _policy()
    assert (policy.max_attempts, policy.retry_seconds) == (3, 60)
    with pytest.raises(FrozenInstanceError):
        policy.max_attempts = 20


@pytest.mark.parametrize(
    "changes",
    [
        {"max_attempts": 0},
        {"max_attempts": 21},
        {"max_attempts": True},
        {"max_attempts": 1.5},
        {"retry_seconds": 0},
        {"retry_seconds": 3601},
        {"retry_seconds": True},
        {"retry_seconds": 1.5},
    ],
)
def test_policy_rejects_unbounded_or_non_integer_values(changes):
    with pytest.raises(InvalidValue):
        _policy(**changes)


@pytest.mark.parametrize("run_id", [RUN, None])
def test_first_admission_changes_only_attention_metadata(run_id):
    original = _attention(run_id=run_id)
    reserved = _reserve(original)
    assert reserved.attention_attempts == 1
    assert reserved.attention_retry_at == NOW + timedelta(seconds=60)
    before, after = asdict(original), asdict(reserved)
    for key in ("attention_attempts", "attention_retry_at"):
        before.pop(key)
        after.pop(key)
    assert before == after, "admission cannot reopen status or change run, generation, or lease"
    assert original.attention_attempts == 0, "the persisted input remains immutable"


def test_retry_is_blocked_before_the_boundary_and_admitted_at_equality():
    first = _reserve(_attention())
    with pytest.raises(IllegalTransition):
        _reserve(first, now=first.attention_retry_at - timedelta(microseconds=1))
    second = _reserve(first, now=first.attention_retry_at)
    assert second.attention_attempts == 2
    assert second.attention_retry_at == first.attention_retry_at + timedelta(seconds=60)


def test_a_restart_uses_the_persisted_budget_even_when_previous_handover_died():
    # Reconstruct the stored claim, as a new worker does after admission committed.
    admitted = _reserve(_attention())
    restarted = contracts.WakeupClaim(**asdict(admitted))
    with pytest.raises(IllegalTransition):
        _reserve(restarted, now=NOW + timedelta(seconds=59))
    second = _reserve(restarted, now=restarted.attention_retry_at)
    third = _reserve(second, now=second.attention_retry_at)
    with pytest.raises(IllegalTransition):
        _reserve(third, now=third.attention_retry_at + timedelta(days=1))
    assert (third.status, third.attention_attempts) == (contracts.WakeupClaimStatus.ATTENTION, 3)
    assert (third.claim_generation, third.attempts, third.run_id) == (3, 3, RUN)


def test_admission_time_must_be_aware_and_is_canonical_utc():
    with pytest.raises(InvalidValue):
        _reserve(_attention(), now=NOW.replace(tzinfo=None))
    same_instant = NOW.astimezone(timezone(timedelta(hours=9)))
    admitted = _reserve(_attention(), now=same_instant)
    assert admitted.attention_retry_at == NOW + timedelta(seconds=60)
    assert admitted.attention_retry_at.utcoffset() == timedelta(0)


def test_the_explicit_hard_limit_keeps_final_attention_unresolved():
    prior = replace(_attention(), attention_attempts=19, attention_retry_at=NOW)
    policy = _policy(max_attempts=20, retry_seconds=3600)
    final = _reserve(prior, policy=policy)
    assert final.attention_attempts == 20
    assert final.attention_retry_at == NOW + timedelta(hours=1)
    assert final.status is contracts.WakeupClaimStatus.ATTENTION and final.run_id == RUN
    with pytest.raises(IllegalTransition):
        _reserve(final, now=final.attention_retry_at, policy=policy)


@pytest.mark.parametrize(
    "changes",
    [
        {"attention_attempts": -1},
        {"attention_attempts": 21, "attention_retry_at": NOW},
        {"attention_attempts": True, "attention_retry_at": NOW},
        {"attention_attempts": 1, "attention_retry_at": None},
        {"attention_attempts": 0, "attention_retry_at": NOW},
        {"attention_attempts": 1, "attention_retry_at": NOW.replace(tzinfo=None)},
        {"attention_attempts": 1, "attention_retry_at": "2026-10-05T08:00:00Z"},
    ],
)
def test_claim_metadata_is_validated_as_a_pair(changes):
    # Establish the new public contract before dataclasses.replace sees the new fields.
    _policy()
    with pytest.raises(InvalidValue):
        replace(_attention(), **changes)


@pytest.mark.parametrize(
    "status", [contracts.WakeupClaimStatus.LINKED, contracts.WakeupClaimStatus.DONE]
)
def test_admission_cannot_reopen_a_live_or_completed_run(status):
    closed_run = replace(_attention(), status=status)
    with pytest.raises(IllegalTransition):
        _reserve(closed_run)
    _policy()
    with pytest.raises(InvalidValue):
        replace(closed_run, attention_attempts=1, attention_retry_at=NOW)
