"""Exact reviewed public time must bind the step; no PG/dispatch authority."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.manager_contact_delivery import inquiry_steps
from src.domain.services.manager_contact_preview import (
    ContactChannel,
    ContactPurpose,
    ContactScope,
    ContactSender,
    ContactSenderKind,
)

P = "00000000-0000-4000-8000-000000000001"
AT = datetime(2026, 10, 6, 7, tzinfo=UTC)
DUE = AT + timedelta(minutes=30)


def reviewed():
    return ContactScope(
        ContactPurpose.TRANSACTIONAL_INFORMATION,
        (P,),
        ContactChannel.APP,
        "근무 가능한 시간을 응답해 주세요.",
        AT,
        AT + timedelta(hours=1),
        1,
        1,
        ContactSender(ContactSenderKind.HUMAN, P),
        followup_at=DUE,
    )


def build(contact=None, at=DUE):
    return inquiry_steps(
        preparation_id=P,
        tenant_id=P,
        store_id=P,
        vacancy_id=P,
        contact=contact or reviewed(),
        followup_at=at,
    )


def test_exact_public_due_is_retained_in_its_contact_step():
    steps = build()
    assert steps[1].not_before == reviewed().followup_at
    assert steps[1].to_step(1)["not_before"] == reviewed().followup_at.isoformat()


def test_changing_only_timer_without_new_public_review_is_refused():
    with pytest.raises(InvalidValue, match="reviewed"):
        build(at=DUE + timedelta(minutes=1))


def test_legacy_count_only_review_cannot_acquire_a_new_followup_time():
    with pytest.raises(InvalidValue, match="reviewed"):
        build(replace(reviewed(), followup_at=None))


def test_direct_step_reconstruction_cannot_change_the_publicly_reviewed_time():
    with pytest.raises(InvalidValue, match="reviewed"):
        replace(build()[1], not_before=DUE + timedelta(minutes=1))
