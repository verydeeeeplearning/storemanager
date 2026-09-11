"""Reassignment edits assignments; only explicit open starts scheduled work."""

from dataclasses import replace
from datetime import timedelta

import pytest
from src.domain.entities.operation_session import OperationSessionState
from src.domain.errors import IllegalTransition, InvalidValue

from test.unit.exe.test_operation_session import NOW, _result, _session


def test_scheduled_reassignment_preserves_unstarted_pin_and_timing():
    original = _session()
    changed = original.reassign(
        item_id="fridge-temperature",
        assignee_id="staff:2",
        manager_audit_ref="audit:prestart-change",
        now=NOW + timedelta(minutes=1),
    )
    assert changed.lifecycle is OperationSessionState.SCHEDULED
    assert changed.opened_at is None and changed.closed_at is None
    assert changed.version == original.version + 1
    assert changed.template_items == original.template_items
    assert changed.template_sha256 == original.template_sha256
    assert changed.created_at == original.created_at and changed.due_at == original.due_at
    assert changed.item_results[0].assignee_id == "staff:2"
    assert changed.item_results[0].deterministic_check_refs == ("audit:prestart-change",)


def test_new_assignee_cannot_submit_results_before_explicit_open():
    changed = _session().reassign(
        item_id="fridge-temperature",
        assignee_id="staff:2",
        manager_audit_ref="audit:prestart-change",
        now=NOW + timedelta(minutes=1),
    )
    with pytest.raises(IllegalTransition, match="not accepting item evidence"):
        changed.record_result(
            result=replace(_result(), assignee_id="staff:2"),
            now=NOW + timedelta(minutes=7),
        )


def test_explicit_open_after_reassignment_starts_the_new_assignment():
    changed = _session().reassign(
        item_id="fridge-temperature",
        assignee_id="staff:2",
        manager_audit_ref="audit:prestart-change",
        now=NOW + timedelta(minutes=1),
    )
    opened = changed.open(now=NOW + timedelta(minutes=2))
    assert opened.lifecycle is OperationSessionState.OPEN
    assert opened.opened_at == NOW + timedelta(minutes=2)
    assert opened.item_results[0].assignee_id == "staff:2"
    assert opened.version == changed.version + 1


@pytest.mark.parametrize("lifecycle", [OperationSessionState.OPEN, OperationSessionState.EXCEPTION])
def test_ongoing_reassignment_still_returns_to_collection(lifecycle):
    original = replace(_session().open(now=NOW), lifecycle=lifecycle)
    changed = original.reassign(
        item_id="fridge-temperature",
        assignee_id="staff:2",
        manager_audit_ref="audit:ongoing-change",
        now=NOW + timedelta(minutes=1),
    )
    assert changed.lifecycle is OperationSessionState.COLLECTING
    assert changed.opened_at == original.opened_at


@pytest.mark.parametrize("terminal", ["closed", "cancelled"])
def test_terminal_reassignment_is_still_rejected(terminal):
    if terminal == "closed":
        original = (
            _session()
            .open(now=NOW)
            .record_result(result=_result(), now=NOW + timedelta(minutes=7))
            .close(now=NOW + timedelta(minutes=8))
        )
    else:
        original = _session().cancel(reason_ref="audit:cancel", now=NOW)
    with pytest.raises(IllegalTransition, match="terminal session"):
        original.reassign(
            item_id="fridge-temperature",
            assignee_id="staff:2",
            manager_audit_ref="audit:late-change",
            now=NOW + timedelta(minutes=9),
        )


def test_failed_scheduled_reassignment_does_not_mutate_the_aggregate():
    original = _session()
    with pytest.raises(InvalidValue, match="outside the frozen template"):
        original.reassign(
            item_id="absent",
            assignee_id="staff:2",
            manager_audit_ref="audit:bad-item",
            now=NOW + timedelta(minutes=1),
        )
    assert original.lifecycle is OperationSessionState.SCHEDULED
    assert original.version == 1 and original.item_results[0].assignee_id == "staff:1"
