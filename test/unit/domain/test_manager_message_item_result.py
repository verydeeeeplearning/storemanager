"""PLAN_68A K04: typed non-work item results never claim accepted or completed work."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from src.domain.entities.manager_intent import ManagerIntentKind
from src.domain.entities.manager_message_item_result import (
    ManagerMessageItemResult,
    item_result_payload,
)
from src.domain.entities.manager_next_action import ManagerActionBasis
from src.domain.errors import InvalidValue

NOW = datetime(2026, 10, 4, 5, 0, tzinfo=UTC)
BASIS = ManagerActionBasis("message:input", 1, NOW, NOW + timedelta(hours=1))
UUID = "11111111-1111-4111-8111-111111111111"
EVIDENCE = "22222222-2222-4222-8222-222222222222"


def unsupported() -> ManagerMessageItemResult:
    return ManagerMessageItemResult(
        UUID,
        UUID,
        UUID,
        UUID,
        1,
        0,
        ManagerIntentKind.TASK,
        "unsupported",
        "unsupported",
        "unsupported",
        (),
        (BASIS,),
        "a" * 64,
        UUID,
        1,
        None,
        NOW,
        NOW + timedelta(days=1),
    )


def clarification(reason: str, missing: tuple[str, ...], evidence: str | None = None):
    return replace(
        unsupported(),
        workload="margin",
        disposition="clarification",
        reason_code=reason,
        missing_inputs=missing,
        evidence_id=evidence,
    )


def test_valid_results_cover_each_reason():
    assert unsupported().disposition == "unsupported"
    assert clarification("target_required", ("input:target",)).missing_inputs == ("input:target",)
    assert clarification("details_required", ("input:human_decision",)).evidence_id is None
    question = clarification("evidence_required", ("input:cost_coverage",), EVIDENCE)
    assert question.evidence_id == EVIDENCE


def test_payload_is_plain_json_with_the_stored_fields():
    payload = item_result_payload(clarification("target_required", ("input:target",)))
    assert payload["reason_code"] == "target_required"
    assert payload["missing_inputs"] == ["input:target"]
    assert payload["kind"] == "task"


@pytest.mark.parametrize(
    "change",
    [
        {"disposition": "accepted"},
        {"disposition": "completed"},
        {"reason_code": "answered"},
        {"item_index": 20},
        {"item_index": -1},
        {"claim_generation": 0},
        {"basis": ()},
        {"input_sha256": "not-a-digest"},
        {"tenant_id": "tenant"},
        {"missing_inputs": ("input:target", "input:target")},
        {"missing_inputs": ("input:unknown",)},
        {"workload": "made_up"},
        {"expires_at": NOW},
        {"created_at": NOW.replace(tzinfo=None)},
    ],
)
def test_unbounded_or_work_claiming_results_are_rejected(change):
    with pytest.raises(InvalidValue):
        replace(unsupported(), **change)


@pytest.mark.parametrize(
    ("reason", "missing", "evidence"),
    [
        # Unsupported needs the unsupported workload and no inputs.
        ("unsupported", ("input:target",), None),
        # Each clarification names exactly its own missing input.
        ("target_required", ("input:human_decision",), None),
        ("details_required", ("input:target",), None),
        ("target_required", (), None),
        # Only a data question carries evidence, and it must.
        ("details_required", ("input:human_decision",), EVIDENCE),
        ("evidence_required", ("input:cost_coverage",), None),
    ],
)
def test_reason_inputs_and_evidence_must_agree(reason, missing, evidence):
    with pytest.raises(InvalidValue):
        clarification(reason, missing, evidence)


def test_unsupported_disposition_requires_the_unsupported_workload():
    with pytest.raises(InvalidValue):
        replace(unsupported(), workload="margin")


def owner_not_wired(kind=ManagerIntentKind.RESPONSIBILITY):
    return replace(unsupported(), kind=kind, workload="margin", reason_code="owner_not_wired")


@pytest.mark.parametrize(
    "kind",
    [
        ManagerIntentKind.QUESTION,
        ManagerIntentKind.RESPONSIBILITY,
        ManagerIntentKind.CHANGE,
        ManagerIntentKind.STOP,
    ],
)
def test_a_supported_item_without_an_owner_closes_as_owner_not_wired(kind):
    """M1 gate: a confident non-task item closes explicitly instead of waiting forever."""
    result = owner_not_wired(kind)
    assert (result.disposition, result.reason_code) == ("unsupported", "owner_not_wired")


@pytest.mark.parametrize(
    "change",
    [
        # A task always has the plan owner, so it can never be ownerless.
        {"kind": ManagerIntentKind.TASK},
        # An out-of-scope request is 'unsupported', not 'owner not wired'.
        {"workload": "unsupported"},
        {"missing_inputs": ("input:target",)},
        {"evidence_id": EVIDENCE},
        {"disposition": "clarification", "missing_inputs": ("input:human_decision",)},
    ],
)
def test_owner_not_wired_cannot_hide_other_outcomes(change):
    with pytest.raises(InvalidValue):
        replace(owner_not_wired(), **change)


STORE_REF = f"store:{UUID}"
CASE_REF = f"case:{EVIDENCE}"


@pytest.mark.parametrize(
    ("kind", "targets", "needs_target"),
    [
        (ManagerIntentKind.TASK, (STORE_REF,), False),
        (ManagerIntentKind.QUESTION, (STORE_REF,), False),
        (ManagerIntentKind.TASK, (), True),
        (ManagerIntentKind.TASK, (STORE_REF, f"store:{EVIDENCE}"), True),
        # '그거 취소/변경': a stop or change must name the existing case it acts on.
        (ManagerIntentKind.STOP, (), True),
        (ManagerIntentKind.STOP, (STORE_REF,), True),
        (ManagerIntentKind.CHANGE, (STORE_REF,), True),
        (ManagerIntentKind.STOP, (CASE_REF,), False),
        (ManagerIntentKind.CHANGE, (CASE_REF,), False),
    ],
)
def test_stop_and_change_without_case_target_need_target(kind, targets, needs_target):
    """The adapter rule mirrors app.require_manager_message_item_result() (0143)."""
    from src.domain.entities.manager_intelligence import ManagerInterpretationItem
    from src.infrastructure.persistence.manager_message_item_results import _target_required

    item = ManagerInterpretationItem(kind, "margin", "그거 처리해 줘.", targets, (), None)
    assert _target_required(item) is needs_target
