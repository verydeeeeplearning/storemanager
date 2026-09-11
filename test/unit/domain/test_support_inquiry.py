from __future__ import annotations

import pytest
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.domain.services.support_inquiry import (
    InquiryEventKind,
    InquiryState,
    event_for_transition,
    inquiry_target_for,
    require_idempotency_key,
    require_inquiry_transition,
)


def test_support_lifecycle_is_strict_and_replayable_in_order() -> None:
    state = InquiryState.RECEIVED
    for target in (
        InquiryState.ASSIGNED,
        InquiryState.ANSWERED,
        InquiryState.CUSTOMER_CONFIRMED,
        InquiryState.CLOSED,
    ):
        state = require_inquiry_transition(state, target)
    assert state is InquiryState.CLOSED
    assert event_for_transition(InquiryState.ANSWERED) is InquiryEventKind.REPLIED


@pytest.mark.parametrize(
    ("current", "target"),
    ((InquiryState.RECEIVED, InquiryState.ANSWERED), (InquiryState.ANSWERED, InquiryState.CLOSED)),
)
def test_skipping_support_actor_or_customer_step_is_rejected(
    current: InquiryState, target: InquiryState
) -> None:
    with pytest.raises(IllegalTransition):
        require_inquiry_transition(current, target)


def test_support_recipient_is_server_derived_and_unknown_sender_is_denied() -> None:
    assert inquiry_target_for("staff") == "store_manager"
    assert inquiry_target_for("manager") == "hq_admin"
    with pytest.raises(PermissionDenied):
        inquiry_target_for("auditor")


def test_command_key_is_bounded_and_required() -> None:
    assert require_idempotency_key(" reply-1 ") == "reply-1"
    with pytest.raises(InvalidValue):
        require_idempotency_key(None)
    with pytest.raises(InvalidValue):
        require_idempotency_key("x" * 201)
