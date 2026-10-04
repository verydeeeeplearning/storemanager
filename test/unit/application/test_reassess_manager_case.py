"""PLAN68 K08-A: one reassessment run judges the case again on new facts.

The use case only orders the steps. A finished run is never judged twice. A new action is
published and selected; the same action chosen again and again, the reassessment limit, an
exhausted model budget and a rejected candidate go to a person. When new facts arrive while
the model judged, the selection is refused and the reassessment is reserved again.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from src.application.use_cases.reassess_manager_case import ReassessManagerCase
from src.domain.entities.manager_intelligence import (
    ManagerNextActionCandidate,
    ManagerToolOption,
)
from src.domain.entities.manager_next_action import ManagerActionBasis, NextActionKind
from src.domain.entities.manager_reassessment import ActionSignature, ManagerReassessmentInput
from src.domain.entities.manager_responsibility import ManagerContractConflict, ManagerWorkScope
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports.manager_reassessment import (
    ReassessmentJudgement,
    ReassessmentMaterial,
    ReassessmentOutcome,
    ReassessmentStopped,
    ReassessmentToolCall,
)

from test.builders import make_run_context

TENANT = "11111111-1111-4111-8111-111111111111"
STORE = "22222222-2222-4222-8222-222222222222"
CASE = "33333333-3333-4333-8333-333333333333"
COMMITMENT = "44444444-4444-4444-8444-444444444444"
OWNER = "55555555-5555-4555-8555-555555555555"
HEAD = "66666666-6666-4666-8666-666666666666"
NOW = datetime(2026, 10, 5, 3, 0, tzinfo=UTC)
CONTEXT = make_run_context(capability="mgr01")
CASE_REF = f"manager-case:{CASE}"
EVIDENCE = ReassessmentToolCall("manager_margin_evidence", "executed", "state:ctx:1")


def _material(previous: tuple[ActionSignature, ...] = ()) -> ReassessmentMaterial:
    value = ManagerReassessmentInput(
        scope=ManagerWorkScope(TENANT, STORE),
        case_id=CASE,
        case_version=4,
        commitment_id=COMMITMENT,
        owner_actor_id=OWNER,
        feature_id="F05",
        summary="오늘 상품별 마진을 확인합니다.",
        previous_action=None,
        basis=(ManagerActionBasis(CASE_REF, 4, NOW, NOW + timedelta(hours=1)),),
        facts=((CASE_REF, "판매량 자료가 새로 들어왔습니다."),),
        tools=(
            ManagerToolOption("manager_margin_evidence", "read"),
            ManagerToolOption("manager_margin_compute", "compute"),
        ),
        expected_result_refs=("result:margin_assessment",),
        now=NOW,
        expires_at=NOW + timedelta(minutes=10),
    )
    return ReassessmentMaterial(value, previous, HEAD, 1)


def _candidate(kind: NextActionKind = NextActionKind.COMPUTE) -> ManagerNextActionCandidate:
    compute = kind is NextActionKind.COMPUTE
    return ManagerNextActionCandidate(
        kind,
        (CASE_REF,),
        "manager_margin_compute" if compute else None,
        {},
        "result:margin_assessment",
        "evidence_complete" if compute else "await_event",
        "observed" if compute else "partial",
        (),
        None if compute else "new_evidence",
        None,
    )


WAIT = ActionSignature(NextActionKind.WAIT, None, "new_evidence", ())


class Fakes:
    def __init__(
        self,
        *,
        recorded: ReassessmentOutcome | None = None,
        material: ReassessmentMaterial | None = None,
        judgement: ReassessmentJudgement | Exception | None = None,
        publish_error: Exception | None = None,
        load_error: Exception | None = None,
        handed_over: ReassessmentOutcome = ReassessmentOutcome.ESCALATED,
    ) -> None:
        self._recorded, self._load_error = recorded, load_error
        self.material = material or _material()
        self.judgement = judgement or ReassessmentJudgement(_candidate(), (EVIDENCE,))
        self.publish_error = publish_error
        self.handed_over = handed_over
        self.calls: list[tuple] = []

    # source port
    def recorded(self, context):
        self.calls.append(("recorded",))
        return self._recorded

    def load(self, context):
        self.calls.append(("load",))
        if self._load_error is not None:
            raise self._load_error
        return self.material

    # judge port
    def judge(self, context, value):
        self.calls.append(("judge", value.digest))
        if isinstance(self.judgement, Exception):
            raise self.judgement
        return self.judgement

    # results port
    def publish(self, context, material, judgement):
        self.calls.append(("publish", judgement.candidate.action_kind))
        if self.publish_error is not None:
            raise self.publish_error

    def hand_over(self, context, material, *, reason_code, tool_calls, candidate=None):
        self.calls.append(("hand_over", reason_code, tool_calls, candidate))
        return self.handed_over

    def reserve_again(self, context, material, judgement):
        self.calls.append(("reserve_again",))
        return ReassessmentOutcome.RESERVED_AGAIN

    def names(self) -> list[str]:
        return [call[0] for call in self.calls]


def _run(fakes: Fakes, **kwargs) -> ReassessmentOutcome:
    use_case = ReassessManagerCase(source=fakes, judge=fakes, results=fakes, **kwargs)
    return use_case(CONTEXT)


def test_a_new_action_is_published_and_selected():
    fakes = Fakes()
    assert _run(fakes) is ReassessmentOutcome.SELECTED
    assert fakes.names() == ["recorded", "load", "judge", "publish"]
    assert fakes.calls[2] == ("judge", fakes.material.input.digest)


def test_a_finished_run_is_never_judged_twice():
    fakes = Fakes(recorded=ReassessmentOutcome.SELECTED)
    assert _run(fakes) is ReassessmentOutcome.REPLAYED
    assert fakes.names() == ["recorded"]


def test_the_same_action_after_two_repeats_goes_to_a_person():
    wait = ReassessmentJudgement(_candidate(NextActionKind.WAIT), (EVIDENCE,))
    fakes = Fakes(material=_material((WAIT, WAIT)), judgement=wait)
    assert _run(fakes) is ReassessmentOutcome.ESCALATED
    [hand_over] = [call for call in fakes.calls if call[0] == "hand_over"]
    assert hand_over[1] == "repeated_action"
    assert hand_over[2] == (EVIDENCE,) and hand_over[3] == wait.candidate
    assert "publish" not in fakes.names()


def test_the_reassessment_limit_goes_to_a_person():
    previous = tuple(
        ActionSignature(NextActionKind.WAIT, None, "new_evidence", (f"input:{i}",))
        for i in range(3)
    )
    fakes = Fakes(material=_material(previous))
    assert _run(fakes, max_reassessments=3) is ReassessmentOutcome.ESCALATED
    assert fakes.calls[-1][1] == "reassessment_limit"


@pytest.mark.parametrize("reason", ["model_budget_exhausted", "candidate_rejected"])
def test_a_stopped_judgement_goes_to_a_person_with_its_tool_record(reason):
    rejected = ReassessmentToolCall("delete_everything", "rejected", None)
    fakes = Fakes(judgement=ReassessmentStopped(reason, (EVIDENCE, rejected)))
    assert _run(fakes) is ReassessmentOutcome.ESCALATED
    assert fakes.calls[-1] == ("hand_over", reason, (EVIDENCE, rejected), None)


def test_new_facts_during_the_judgement_reserve_the_reassessment_again():
    fakes = Fakes(
        publish_error=ManagerContractConflict("decision head/subject/stop version differs")
    )
    assert _run(fakes) is ReassessmentOutcome.RESERVED_AGAIN
    assert fakes.names() == ["recorded", "load", "judge", "publish", "reserve_again"]


def test_an_acceptor_who_lost_access_is_not_judged_for():
    fakes = Fakes(load_error=PermissionDenied("owner left the store"))
    assert _run(fakes) is ReassessmentOutcome.ESCALATED
    assert fakes.calls[-1] == ("hand_over", "owner_access_lost", (), None)
    assert "judge" not in fakes.names()


def test_a_judge_permission_failure_is_not_retried_as_a_new_judgement():
    fakes = Fakes(judgement=PermissionDenied("frozen policy"))
    with pytest.raises(PermissionDenied):
        _run(fakes)
    assert "publish" not in fakes.names() and "hand_over" not in fakes.names()


def test_a_case_that_left_monitoring_is_closed_instead_of_escalated():
    fakes = Fakes(
        load_error=PermissionDenied("owner left the store"),
        handed_over=ReassessmentOutcome.CLOSED,
    )
    assert _run(fakes) is ReassessmentOutcome.CLOSED


def test_an_occurrence_closed_before_loading_is_closed_without_judging():
    fakes = Fakes(
        load_error=ManagerContractConflict("the reassessment occurrence is closed"),
        handed_over=ReassessmentOutcome.CLOSED,
    )
    assert _run(fakes) is ReassessmentOutcome.CLOSED
    assert fakes.calls[-1] == ("hand_over", "case_unavailable", (), None)
    assert "judge" not in fakes.names()
