"""A background schedule consumer never discovers or locks a wider scope."""

from uuid import uuid4

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.persistence.store_workflow_schedules import PostgresStoreWorkflowSchedules


@pytest.mark.parametrize(
    "stores,workflows,limit",
    [
        ((), None, 25),
        ((str(uuid4()),), None, 0),
        ((str(uuid4()),), None, 101),
        (("not-a-store",), None, 25),
        ((str(uuid4()),), ("not-a-workflow",), 25),
    ],
)
def test_invalid_scope_never_opens_a_connection(stores, workflows, limit):
    def forbidden():
        raise AssertionError("scope must be rejected before database discovery")

    consumer = PostgresStoreWorkflowSchedules(forbidden, lambda *_args, **_kwargs: {})
    with pytest.raises(InvalidValue):
        consumer.run_once(str(uuid4()), store_ids=stores, workflow_ids=workflows, limit=limit)


def test_empty_workflow_scope_returns_without_discovery():
    def forbidden():
        raise AssertionError("empty explicit scope must never become all workflows")

    consumer = PostgresStoreWorkflowSchedules(forbidden, lambda *_args, **_kwargs: {})
    assert consumer.run_once(str(uuid4()), store_ids=(str(uuid4()),), workflow_ids=()) == {
        "scanned": 0,
        "queued": 0,
        "outcomes": [],
        "errors": [],
    }
