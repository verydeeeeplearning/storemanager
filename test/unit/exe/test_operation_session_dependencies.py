"""PLAN_61 2.2: evidence cannot finish work before its direct predecessors settle."""

from dataclasses import replace
from uuid import uuid4

import pytest
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidenceRule,
    OperationItemStatus,
    OperationSession,
)
from src.domain.errors import IllegalTransition, InvalidValue

from test.unit.exe.test_operation_session import NOW, _evidence
from test.unit.exe.test_operation_session_work_plan import _arguments, _plan


def session():
    plan = _plan()
    simple = OperationEvidenceRule((EvidenceKind.CHECK,), 1)
    plan = replace(plan, items=tuple(replace(item, evidence_rule=simple) for item in plan.items))
    return OperationSession.schedule(**_arguments(plan), execution_store_id=str(uuid4())).open(
        now=NOW
    )


def result(value, index, status=OperationItemStatus.DONE):
    return replace(
        value.item_results[index],
        status=status,
        evidence=(_evidence(EvidenceKind.CHECK, str(uuid4())),),
        override_ref="audit:manager-waive" if status is OperationItemStatus.WAIVED else None,
    )


@pytest.mark.parametrize(
    "status",
    [
        OperationItemStatus.MISSING,
        OperationItemStatus.UNCERTAIN,
        OperationItemStatus.REJECTED,
    ],
)
def test_dependent_done_rejects_each_unsettled_predecessor(status):
    value = session()
    value = value.record_result(result=result(value, 0, status), now=NOW)
    with pytest.raises(IllegalTransition, match="dependencies"):
        value.record_result(result=result(value, 1), now=NOW)


@pytest.mark.parametrize("status", [OperationItemStatus.DONE, OperationItemStatus.WAIVED])
def test_existing_completion_states_unlock_dependent_done(status):
    value = session()
    value = value.record_result(result=result(value, 0, status), now=NOW)
    completed = value.record_result(result=result(value, 1), now=NOW)
    assert completed.item_results[1].status is OperationItemStatus.DONE
    assert completed.template_sha256 == value.template_sha256
    assert completed.template_items == value.template_items


def test_partial_projection_never_guesses_hidden_predecessor_done():
    value = session()
    value = replace(
        value, template_items=value.template_items[1:], item_results=value.item_results[1:]
    )
    with pytest.raises(IllegalTransition, match="dependencies"):
        value.record_result(result=result(value, 0), now=NOW)


def test_trusted_transaction_readiness_accepts_partial_projection_without_fake_results():
    value = session()
    value = replace(
        value, template_items=value.template_items[1:], item_results=value.item_results[1:]
    )
    changed = value.record_result(result=result(value, 0), now=NOW, dependencies_satisfied=True)
    assert len(changed.item_results) == 1
    assert changed.item_results[0].status is OperationItemStatus.DONE


def test_authoritative_false_beats_stale_visible_completion():
    value = session()
    value = value.record_result(result=result(value, 0), now=NOW)
    with pytest.raises(IllegalTransition, match="dependencies"):
        value.record_result(result=result(value, 1), now=NOW, dependencies_satisfied=False)


def test_authoritative_false_beats_legacy_snapshot_missing_dependency_fields():
    value = session()
    value = replace(
        value, template_items=tuple(replace(item, depends_on=()) for item in value.template_items)
    )
    with pytest.raises(IllegalTransition, match="dependencies"):
        value.record_result(result=result(value, 1), now=NOW, dependencies_satisfied=False)


@pytest.mark.parametrize(
    "status",
    [
        OperationItemStatus.MISSING,
        OperationItemStatus.UNCERTAIN,
        OperationItemStatus.REJECTED,
        OperationItemStatus.WAIVED,
    ],
)
def test_unsettled_predecessor_does_not_hide_observations_or_manager_exception(status):
    value = session()
    changed = value.record_result(result=result(value, 1, status), now=NOW)
    assert changed.item_results[1].status is status


def test_waiver_still_requires_manager_audit_reference():
    value = session()
    with pytest.raises(InvalidValue, match="manager override"):
        value.record_result(
            result=replace(result(value, 1, OperationItemStatus.WAIVED), override_ref=None), now=NOW
        )


def test_reassigning_predecessor_requires_new_completion_before_new_dependent_done():
    value = session()
    value = value.record_result(result=result(value, 0), now=NOW)
    value = value.reassign(
        item_id=value.item_results[0].item_id,
        assignee_id="staff:new",
        manager_audit_ref="audit:reassign",
        now=NOW,
    )
    with pytest.raises(IllegalTransition, match="dependencies"):
        value.record_result(result=result(value, 1), now=NOW)
