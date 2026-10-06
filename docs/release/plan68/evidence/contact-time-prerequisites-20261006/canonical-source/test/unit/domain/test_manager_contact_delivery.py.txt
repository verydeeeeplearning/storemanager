"""Candidate inquiry scope only; actual source/queue/delivery still required."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.services.manager_contact_delivery import (
    CONTACT_DELIVERY_TOOL,
    INQUIRY_POLICY_TOOL,
    inquiry_steps,
)
from src.domain.services.manager_contact_preview import (
    ContactChannel,
    ContactPurpose,
    ContactScope,
    ContactSender,
    ContactSenderKind,
)

P = "00000000-0000-4000-8000-000000000001"
R = "00000000-0000-4000-8000-000000000002"
window = datetime(2026, 10, 6, 7, tzinfo=UTC)
contact = ContactScope(
    ContactPurpose.TRANSACTIONAL_INFORMATION,
    (R, P),
    ContactChannel.APP,
    "17–21시 결원 근무 가능 여부를 앱에서 응답해 주세요.",
    window,
    window + timedelta(hours=1),
    1,
    1,
    ContactSender(ContactSenderKind.HUMAN, P),
    followup_at=window + timedelta(minutes=30),
)


def build(c=contact, at=window + timedelta(minutes=30)):
    return inquiry_steps(
        preparation_id=P, tenant_id=P, store_id=P, vacancy_id=P, contact=c, followup_at=at
    )


def test_exact_recipients_message_phase_and_due_are_frozen_without_hidden_repeat():
    steps = build()
    assert [(s.recipient_id, s.phase) for s in steps] == [
        (P, "initial"),
        (R, "initial"),
        (P, "followup"),
        (R, "followup"),
    ]
    assert len({s.to_step(i)["idempotency_key"] for i, s in enumerate(steps)}) == 4
    for i, s in enumerate(steps):
        assert s.to_payload()["message"] == contact.message
        assert s.to_step(i)["not_before"] == s.to_payload()["not_before"]
        assert s.to_step(i)["precondition_step_ids"] == []


def test_changed_due_changes_the_exact_payload_binding():
    later = window + timedelta(minutes=31)
    one, two = build(), build(replace(contact, followup_at=later), at=later)
    assert one[0].to_step(0) == two[0].to_step(0)
    assert one[2].to_step(2)["payload_hash"] != two[2].to_step(2)["payload_hash"]


def test_mutating_a_projection_does_not_change_the_immutable_reviewed_step():
    [first, *_] = build()
    payload = first.to_payload()
    payload["message"] = "changed"
    assert first.to_payload()["message"] == contact.message


def test_inquiry_has_separate_authority_from_schedule_publication():
    assert INQUIRY_POLICY_TOOL == "schedule_vacancy_inquire"
    assert CONTACT_DELIVERY_TOOL == "manager_vacancy_contact"
    assert INQUIRY_POLICY_TOOL != "schedule_confirm"


def test_zero_followup_contains_only_one_initial_per_recipient():
    steps = build(replace(contact, followup_count=0, followup_at=None), at=None)
    assert [(s.recipient_id, s.phase) for s in steps] == [(P, "initial"), (R, "initial")]


@pytest.mark.parametrize(
    "at", [None, window, window + timedelta(hours=1), "later", datetime(2026, 10, 6, 7, 30)]
)
def test_followup_requires_an_explicit_in_window_instant(at):
    with pytest.raises(InvalidValue):
        build(at=at)


@pytest.mark.parametrize("changes", [{"initial_count": 2}, {"followup_count": 2}])
def test_unreviewed_extra_contact_counts_are_rejected(changes):
    with pytest.raises(InvalidValue):
        build(replace(contact, **changes))


def test_advertisement_is_not_enabled_by_transactional_staff_inquiry():
    with pytest.raises(PermissionDenied):
        build(replace(contact, purpose=ContactPurpose.ADVERTISEMENT))


def test_zero_followup_cannot_keep_an_unreviewed_timer():
    with pytest.raises(InvalidValue):
        build(replace(contact, followup_count=0, followup_at=None))


@pytest.mark.parametrize(
    "changes",
    [
        {"recipient_id": "00000000-0000-4000-8000-000000000003"},
        {"phase": "third"},
        {"phase": "followup"},
        {"not_before": window + timedelta(minutes=1)},
    ],
)
def test_direct_step_reconstruction_cannot_widen_recipient_phase_or_initial_start(changes):
    with pytest.raises(InvalidValue):
        replace(build()[0], **changes)
