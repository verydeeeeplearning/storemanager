"""PLAN68 K08-A: when a case is reassessed by the model, and when reassessing must stop.

User decisions 2026-10-05: reassess only after a recheck saw the source change and did not
resolve the case; never per recheck round. A case a person must look at is not reassessed.
The same facts are judged once, and the same action chosen again and again despite new facts
goes to a person instead of looping.
"""

from __future__ import annotations

import pytest
from src.domain.entities.manager_next_action import NextActionKind
from src.domain.errors import InvalidValue
from src.domain.services.manager_reassessment import (
    REASSESSMENT_PREFIX,
    ActionSignature,
    ReassessmentVerdict,
    is_reassessment_commitment,
    judge_reassessment,
    reassessment_source_ref,
    should_reassess,
)
from src.domain.services.manager_source_read_state import SourceReadState
from src.domain.value_objects.manager import CaseLifecycle

CASE = "33333333-3333-4333-8333-333333333333"
ROUND = "44444444-4444-4444-8444-444444444444"
DIGEST = "a" * 64


def _sig(
    kind: NextActionKind = NextActionKind.WAIT,
    tool: str | None = None,
    wait: str | None = "new_evidence",
    missing: tuple[str, ...] = (),
) -> ActionSignature:
    return ActionSignature(kind, tool, wait, missing)


@pytest.mark.parametrize("state", list(SourceReadState))
def test_only_a_changed_source_triggers_a_reassessment(state):
    expected = state is SourceReadState.CHANGED
    assert (
        should_reassess(
            read_state=state, outcome="keep_monitoring", lifecycle=CaseLifecycle.MONITORING
        )
        is expected
    )


@pytest.mark.parametrize("outcome", ["resolve", "needs_takeover", "skipped"])
def test_a_round_that_did_not_keep_monitoring_does_not_trigger(outcome):
    assert not should_reassess(
        read_state=SourceReadState.CHANGED, outcome=outcome, lifecycle=CaseLifecycle.MONITORING
    )


@pytest.mark.parametrize(
    "lifecycle",
    [CaseLifecycle.NEEDS_TAKEOVER, CaseLifecycle.RESOLVED, CaseLifecycle.CANCELLED],
)
def test_a_case_that_left_monitoring_is_not_reassessed(lifecycle):
    assert not should_reassess(
        read_state=SourceReadState.CHANGED, outcome="keep_monitoring", lifecycle=lifecycle
    )


def test_an_unread_round_never_triggers():
    assert not should_reassess(
        read_state=None, outcome="keep_monitoring", lifecycle=CaseLifecycle.MONITORING
    )


def test_one_round_of_the_same_facts_shares_one_reassessment_key():
    ref = reassessment_source_ref(CASE, ROUND, DIGEST)
    assert ref == f"{REASSESSMENT_PREFIX}{CASE}:{ROUND}:{DIGEST}"
    assert ref == reassessment_source_ref(CASE, ROUND, DIGEST)
    assert is_reassessment_commitment(ref)
    assert not is_reassessment_commitment(f"wakeup-recheck:{CASE}")


def test_facts_that_come_back_in_a_later_round_get_a_new_key():
    later_round = "55555555-5555-4555-8555-555555555555"
    assert reassessment_source_ref(CASE, ROUND, DIGEST) != reassessment_source_ref(
        CASE, later_round, DIGEST
    )


@pytest.mark.parametrize(
    "args",
    [("case-1", ROUND, DIGEST), (CASE, "round-1", DIGEST), (CASE, ROUND, "not-a-digest")],
)
def test_the_reassessment_key_rejects_unbounded_parts(args):
    with pytest.raises(InvalidValue):
        reassessment_source_ref(*args)


def test_a_new_action_is_accepted():
    previous = (_sig(), _sig(NextActionKind.REQUEST_MISSING_INPUT, wait=None, missing=("cost",)))
    verdict = judge_reassessment(
        previous, _sig(NextActionKind.COMPUTE, "manager_margin_compute", None)
    )
    assert verdict is ReassessmentVerdict.ACCEPT


def test_the_same_action_a_third_time_goes_to_a_person():
    assert judge_reassessment((_sig(),), _sig()) is ReassessmentVerdict.ACCEPT
    assert judge_reassessment((_sig(), _sig()), _sig()) is ReassessmentVerdict.ESCALATE_REPEATED
    # An interruption resets the run of identical actions.
    other = _sig(NextActionKind.COMPUTE, "manager_margin_compute", None)
    assert judge_reassessment((_sig(), other, _sig()), _sig()) is ReassessmentVerdict.ACCEPT


def test_the_number_of_reassessments_is_bounded():
    kinds = [NextActionKind.WAIT, NextActionKind.COMPUTE] * 3
    previous = tuple(_sig(kind, wait=f"w{i}") for i, kind in enumerate(kinds))
    verdict = judge_reassessment(previous, _sig(wait="new"), max_reassessments=6)
    assert verdict is ReassessmentVerdict.ESCALATE_LIMIT
    assert (
        judge_reassessment(previous[:5], _sig(wait="new"), max_reassessments=6)
        is ReassessmentVerdict.ACCEPT
    )
    with pytest.raises(InvalidValue):
        judge_reassessment((), _sig(), max_reassessments=0)


def test_the_signature_rejects_a_non_canonical_kind():
    with pytest.raises(InvalidValue):
        ActionSignature("wait", None, None, ())
