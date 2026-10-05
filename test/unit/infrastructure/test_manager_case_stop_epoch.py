"""A new assignment must not resurrect the preceding stop request."""

from dataclasses import replace

import pytest
from src.infrastructure.persistence.manager_case_stop_projection import _current_stop_request
from test.manager_case_support import make_case_change


@pytest.mark.parametrize(
    "reset_event", ["case.assigned", "case.acknowledged", "case.manual_result_attested"]
)
def test_new_work_does_not_resurrect_old_stop_when_the_clock_has_not_advanced(reset_event):
    opened = make_case_change(
        "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
    )
    stopped = replace(
        opened.event,
        event_type="case.lifecycle_transitioned",
        evidence_refs=("manager-control:stop", "manager-case-version:2"),
    )
    assigned = replace(
        opened.event, event_type=reset_event, evidence_refs=("manager-case-version:3",)
    )
    requested, boundary = _current_stop_request((stopped, assigned), version=4)
    assert requested is False
    assert boundary == assigned.occurred_at
    new_stop = replace(stopped, evidence_refs=("manager-control:stop", "manager-case-version:5"))
    assert _current_stop_request((stopped, assigned, new_stop), version=5)[0] is True
