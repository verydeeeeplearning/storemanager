"""PLAN68 K06: the tick stage claims due rechecks, checks the owner, and links one run each."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from src.application.use_cases.consume_manager_wakeups import ConsumeManagerWakeups
from src.domain.entities.wakeup_claim import WakeupClaimStatus, claim_wakeup
from src.domain.entities.wakeup_commitment import (
    CASE_MONITORING_RECHECK,
    WakeupSubjectKind,
    schedule_wakeup,
)
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports.manager_wakeups import DueWakeup, RecheckTarget

TENANT = "11111111-1111-1111-1111-111111111111"
STORE = "22222222-2222-4222-8222-222222222222"
CASE = "33333333-3333-4333-8333-333333333333"
RUN = "55555555-5555-4555-8555-555555555555"
NOW = datetime(2026, 10, 4, 6, 0, tzinfo=UTC)


def _due(index=1, *, attention=False):
    commitment = schedule_wakeup(
        current=None,
        tenant_id=TENANT,
        commitment_id=f"44444444-4444-4444-8444-44444444444{index}",
        subject_kind=WakeupSubjectKind.MANAGER_CASE,
        subject_id=CASE,
        store_id=STORE,
        purpose=CASE_MONITORING_RECHECK,
        due_at=NOW + timedelta(hours=1),
        recurrence_seconds=None,
        source_ref=f"case-event:{index}",
        reason_code="monitoring_resumed",
        created_by="actor-1",
        now=NOW,
    ).commitment
    claim = claim_wakeup(
        None, commitment, owner="tick:1", now=NOW + timedelta(hours=2), lease_seconds=60
    )
    if attention:
        claim = replace(
            claim,
            status=WakeupClaimStatus.ATTENTION,
            lease_owner=None,
            lease_until=None,
            error_code="attempt_limit",
        )
    return DueWakeup(commitment, claim, 1)


TARGET = RecheckTarget(TENANT, CASE, STORE, "actor-1", "owner", "F05", "2026-07-14")


class Fakes:
    def __init__(self, due):
        self.due = due
        self.calls: list[tuple] = []
        self.lost: set[str] = set()
        self.failing_runs = False

    # claims
    def claim_due(self, tenant_id, *, owner, lease_seconds, limit, max_attempts):
        self.calls.append(("claim", tenant_id, owner, lease_seconds, limit, max_attempts))
        return self.due

    def link(self, due, *, owner, run_id):
        self.calls.append(("link", due.commitment.commitment_id, owner, run_id))

    def release(self, due, *, owner, error_code):
        self.calls.append(("release", due.commitment.commitment_id, owner, error_code))

    # targets
    def resolve(self, commitment):
        if commitment.commitment_id in self.lost:
            raise PermissionDenied("membership revoked")
        return TARGET

    # runs
    def create(self, target, commitment):
        if self.failing_runs:
            raise RuntimeError("run store unavailable")
        self.calls.append(("create", target.case_id, commitment.commitment_id))
        return RUN

    # handover
    def hand_over(self, due, *, reason_code):
        self.calls.append(("hand_over", due.commitment.commitment_id, reason_code))


def _consume(fakes, **kwargs):
    values = dict(owner="tick:1", lease_seconds=60, limit=5, max_attempts=3)
    values.update(kwargs)
    return ConsumeManagerWakeups(claims=fakes, targets=fakes, runs=fakes, handover=fakes, **values)


def test_a_due_recheck_gets_one_run_linked_to_its_claim():
    due = _due()
    fakes = Fakes([due])
    report = _consume(fakes).run(TENANT)
    assert report.outcomes == ((due.commitment.commitment_id, "linked"),)
    assert report.errors == ()
    assert fakes.calls == [
        ("claim", TENANT, "tick:1", 60, 5, 3),
        ("create", CASE, due.commitment.commitment_id),
        ("link", due.commitment.commitment_id, "tick:1", RUN),
    ]


def test_lost_owner_authority_hands_the_case_to_a_person_without_a_run():
    due = _due()
    fakes = Fakes([due])
    fakes.lost.add(due.commitment.commitment_id)
    report = _consume(fakes).run(TENANT)
    assert report.outcomes == ((due.commitment.commitment_id, "owner_access_lost"),)
    assert ("hand_over", due.commitment.commitment_id, "owner_access_lost") in fakes.calls
    assert not any(call[0] in {"create", "link"} for call in fakes.calls)


def test_a_claim_out_of_attempts_is_handed_over():
    due = _due(attention=True)
    fakes = Fakes([due])
    report = _consume(fakes).run(TENANT)
    assert report.outcomes == ((due.commitment.commitment_id, "attempt_limit"),)
    assert fakes.calls[-1] == ("hand_over", due.commitment.commitment_id, "attempt_limit")


def test_a_failed_run_creation_releases_the_claim_and_the_pass_continues():
    first, second = _due(1), _due(2)
    fakes = Fakes([first, second])
    fakes.failing_runs = True
    report = _consume(fakes).run(TENANT)
    assert report.outcomes == ()
    assert report.errors == (
        (first.commitment.commitment_id, "RuntimeError"),
        (second.commitment.commitment_id, "RuntimeError"),
    )
    releases = [call for call in fakes.calls if call[0] == "release"]
    assert releases == [
        ("release", first.commitment.commitment_id, "tick:1", "run_unavailable"),
        ("release", second.commitment.commitment_id, "tick:1", "run_unavailable"),
    ]


@pytest.mark.parametrize(
    "changes",
    [dict(owner=" "), dict(limit=0), dict(limit=101), dict(lease_seconds=0), dict(max_attempts=0)],
)
def test_the_stage_bounds_are_explicit(changes):
    with pytest.raises(InvalidValue):
        _consume(Fakes([]), **changes)
