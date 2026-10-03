"""Partial progress cannot impersonate message completion or duplicate item ownership."""

from uuid import uuid4

import pytest
from src.domain.entities.manager_interpretation import ManagerMessageContinuation
from src.domain.errors import InvalidValue


@pytest.mark.parametrize(
    "change", ["duplicate_item", "duplicate_run", "overlap", "empty", "terminal", "index"]
)
def test_invalid_continuation_cannot_hide_or_duplicate_item_ownership(change):
    run_id = str(uuid4())
    params = {"status": "plans_requested", "planning_runs": ((0, run_id),)}
    if change == "duplicate_item":
        params["planning_runs"] = ((0, run_id), (0, str(uuid4())))
    elif change == "duplicate_run":
        params["planning_runs"] = ((0, run_id), (1, run_id))
    elif change == "overlap":
        params.update(status="items_pending", pending_items=(0,))
    elif change == "empty":
        params["planning_runs"] = ()
    elif change == "terminal":
        params["status"] = "completed"
    else:
        params["planning_runs"] = ((20, run_id),)
    with pytest.raises(InvalidValue):
        ManagerMessageContinuation(**params)


def test_mixed_continuation_keeps_pending_item_distinct_from_requested_plan():
    result = ManagerMessageContinuation("items_pending", ((0, str(uuid4())),), (1,))
    assert result.pending_items == (1,)
