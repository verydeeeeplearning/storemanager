"""ctp: the contact use case settles the run's promise only after a complete preparation."""

from datetime import UTC, datetime, timedelta

import pytest
from src.application.use_cases.manager_staff_contact import ManagerStaffContacts
from src.domain.entities.manager_staff_contact import PreparedStaffContact, StaffContactRequest
from src.domain.errors import InvalidValue, PermissionDenied

_START = datetime(2026, 10, 12, 1, tzinfo=UTC)
_CASE = "11111111-1111-4111-8111-111111111111"


def prepared(**changes):
    value = dict(
        preparation_id="p1",
        approval_request_id="a1",
        run_id="r1",
        case_id=_CASE,
        case_version=3,
        prepared_hash="h" * 64,
        window_start=_START,
        window_end=_START + timedelta(hours=36),
        recipient_count=2,
    )
    return PreparedStaffContact(**(value | changes))


class Repository:
    def __init__(self, events, failure=None):
        self.events, self.failure = events, failure

    def prepare(self, context, request, tool_call_id):
        self.events.append(("prepare", tool_call_id))
        if self.failure is not None:
            raise self.failure
        return prepared()


class Settlement:
    def __init__(self, events, failure=None):
        self.events, self.failure = events, failure

    def settle_followup_for_pending_contact(self, context, case_id, *, wait_until, tool_call_id):
        self.events.append(("settle", case_id, wait_until, tool_call_id))
        if self.failure is not None:
            raise self.failure
        return None


REQUEST = StaffContactRequest(
    vacancy_id="v",
    recipient_ids=("a", "b"),
    message="m",
    ends_at=_START + timedelta(hours=36),
)


def service(events, *, failure=None, settlement=True, settle_failure=None):
    return ManagerStaffContacts(
        Repository(events, failure),
        assert_current=lambda context: events.append(("current",)),
        followup_settlement=Settlement(events, settle_failure) if settlement else None,
    )


def test_settlement_runs_after_the_preparation_with_the_contact_window_end():
    events = []
    result = service(events).prepare(object(), REQUEST, "call-1")
    assert result == prepared()
    assert events == [
        ("current",),
        ("prepare", "call-1"),
        ("settle", _CASE, _START + timedelta(hours=36), "call-1"),
    ]


@pytest.mark.parametrize("failure", [InvalidValue("bad"), PermissionDenied("no")])
def test_a_refused_preparation_never_reaches_the_settlement(failure):
    events = []
    with pytest.raises(type(failure)):
        service(events, failure=failure).prepare(object(), REQUEST, "call-1")
    assert [event[0] for event in events] == ["current", "prepare"]


def test_the_service_works_without_a_settlement():
    events = []
    assert service(events, settlement=False).prepare(object(), REQUEST, "call-1") == prepared()
    assert [event[0] for event in events] == ["current", "prepare"]


def test_a_settlement_failure_is_not_hidden_from_the_model():
    events = []
    with pytest.raises(PermissionDenied):
        service(events, settle_failure=PermissionDenied("lease")).prepare(
            object(), REQUEST, "call-1"
        )
    assert [event[0] for event in events] == ["current", "prepare", "settle"]
