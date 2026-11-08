"""Change-set outcomes follow the approved policy: clear and checked edits apply at once."""

import pytest
from src.domain.entities.store_workflow import WorkflowConflict
from src.domain.entities.store_workflow_change import (
    CHANGE_STATUSES,
    change_outcome,
    next_change_status,
    require_undoable,
)


@pytest.mark.parametrize(
    ("status", "outcome"), [("passed", "applied"), ("warning", "applied"), ("blocked", "blocked")]
)
def test_checked_edits_apply_and_blocked_edits_wait(status, outcome):
    assert change_outcome({"status": status}) == outcome


def test_unknown_check_status_never_applies():
    assert change_outcome({"status": "unknown"}) == "blocked"
    assert change_outcome({}) == "blocked"


def test_only_blocked_changes_can_be_cancelled_and_only_applied_changes_undone():
    assert next_change_status("blocked", "cancel") == "cancelled"
    assert next_change_status("applied", "undo") == "undone"
    for status in CHANGE_STATUSES:
        for action in ("cancel", "undo", "apply"):
            if (status, action) in {("blocked", "cancel"), ("applied", "undo")}:
                continue
            with pytest.raises(WorkflowConflict):
                next_change_status(status, action)


def test_undo_requires_that_no_later_edit_replaced_the_applied_revision():
    require_undoable(result_revision=4, head_draft_revision=4)
    with pytest.raises(WorkflowConflict):
        require_undoable(result_revision=4, head_draft_revision=5)
    with pytest.raises(WorkflowConflict):
        require_undoable(result_revision=None, head_draft_revision=4)


def test_statuses_cover_the_ledger_outcomes():
    assert set(CHANGE_STATUSES) == {"applied", "blocked", "cancelled", "undone", "save_failed"}
