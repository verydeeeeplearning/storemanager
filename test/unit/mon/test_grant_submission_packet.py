"""The final review binds a complete source-pinned packet, never four eligibility facts."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest
from src.domain.errors import IllegalTransition, InvalidValue
from src.domain.value_objects.grant_submission_packet import (
    FINAL_PACKET_ACKNOWLEDGEMENTS,
    ApplicationField,
    ApplicationRequirements,
    ApplicationSourcePin,
    PacketAttachment,
    PacketField,
    SubmissionPacket,
)

CASE = "00000000-0000-4000-8000-000000000001"
SOURCE = "a" * 64
NOW = datetime(2026, 10, 14, tzinfo=UTC)
ACKS = FINAL_PACKET_ACKNOWLEDGEMENTS


def requirements():
    return ApplicationRequirements(
        source_version=SOURCE,
        source_pin=ApplicationSourcePin(
            "application-source:reviewed:1", "e" * 64, "official_source"
        ),
        form_ref="application-form:reviewed:1",
        fields=(
            ApplicationField("business_name", "상호", True),
            ApplicationField("plan", "사업 계획", True),
        ),
        required_documents=("business_certificate",),
        destination_ref="application-destination:reviewed:1",
        privacy_terms_ref="application-privacy:reviewed:1",
    )


def packet():
    return SubmissionPacket(
        tenant_id="11111111-1111-4111-8111-111111111111",
        store_id="22222222-2222-4222-8222-222222222222",
        case_id=CASE,
        case_version=9,
        artifact_version=2,
        source_version=SOURCE,
        requirements=requirements(),
        fields=(
            PacketField("business_name", "application-value:1"),
            PacketField("plan", "application-value:2"),
        ),
        attachments=(
            PacketAttachment("business_certificate", "document:approved:1", "b" * 64, "c" * 64),
        ),
    )


def test_four_eligibility_facts_do_not_complete_an_unknown_application_form():
    unknown = ApplicationRequirements(source_version=SOURCE)
    view = replace(packet(), requirements=unknown, fields=())
    assert view.ready_for_final_review is False
    assert set(view.missing_items) == {
        "requirements_source",
        "official_form",
        "required_documents",
        "destination",
        "privacy_terms",
    }
    with pytest.raises(IllegalTransition):
        view.review(
            expected_digest=view.digest, actor_id="owner", reviewed_at=NOW, acknowledgements=ACKS
        )


def test_known_empty_required_documents_differs_from_not_read():
    known = replace(requirements(), required_documents=())
    view = replace(packet(), requirements=known, attachments=())
    assert view.ready_for_final_review
    assert (
        replace(view, requirements=replace(known, required_documents=None)).ready_for_final_review
        is False
    )


def test_missing_form_values_or_documents_block_final_review():
    view = replace(
        packet(), fields=(PacketField("business_name", "application-value:1"),), attachments=()
    )
    assert view.missing_items == ("field:plan", "document:business_certificate")
    assert not view.ready_for_final_review


def test_final_human_review_pins_every_packet_version_and_has_no_external_effect():
    view = packet()
    review = view.review(
        expected_digest=view.digest, actor_id="owner", reviewed_at=NOW, acknowledgements=ACKS
    )
    assert review.packet_digest == view.digest
    assert review.case_id == CASE and review.case_version == 9 and review.artifact_version == 2
    assert review.source_version == SOURCE
    assert review.requirements_digest == view.requirements.digest
    assert review.automatic_submission is False
    assert view.external_effect_count == 0


@pytest.mark.parametrize(
    "change",
    [
        {"case_version": 10},
        {"artifact_version": 3},
        {
            "fields": (
                PacketField("business_name", "application-value:changed"),
                PacketField("plan", "application-value:2"),
            )
        },
        {
            "attachments": (
                PacketAttachment("business_certificate", "document:approved:1", "d" * 64, "c" * 64),
            )
        },
        {
            "requirements": replace(
                requirements(), privacy_terms_ref="application-privacy:reviewed:2"
            )
        },
    ],
)
def test_any_reviewed_packet_change_invalidates_an_old_confirmation(change):
    old = packet()
    current = replace(old, **change)
    assert current.digest != old.digest
    with pytest.raises(IllegalTransition):
        current.review(
            expected_digest=old.digest, actor_id="owner", reviewed_at=NOW, acknowledgements=ACKS
        )


def test_foreign_source_and_missing_acknowledgement_cannot_be_reviewed():
    view = replace(packet(), requirements=replace(requirements(), source_version="d" * 64))
    assert view.missing_items == ("source_version",)
    with pytest.raises(IllegalTransition):
        view.review(
            expected_digest=view.digest, actor_id="owner", reviewed_at=NOW, acknowledgements=ACKS
        )
    with pytest.raises(InvalidValue):
        packet().review(
            expected_digest=packet().digest,
            actor_id="owner",
            reviewed_at=NOW,
            acknowledgements=ACKS - {"recipient_and_privacy_checked"},
        )


def test_unadmitted_fields_duplicate_document_rules_and_raw_values_are_rejected():
    with pytest.raises(InvalidValue):
        replace(requirements(), required_documents=("business_certificate", "business_certificate"))
    with pytest.raises(InvalidValue):
        replace(packet(), fields=(PacketField("foreign_field", "application-value:1"),))
    with pytest.raises(InvalidValue):
        PacketField("business_name", "a raw applicant name")


def test_final_packet_review_cannot_reuse_the_attachment_download_acknowledgements():
    view = packet()
    with pytest.raises(InvalidValue):
        view.review(
            expected_digest=view.digest,
            actor_id="owner",
            reviewed_at=NOW,
            acknowledgements=frozenset(
                {
                    "facts_checked",
                    "privacy_checked",
                    "attachments_checked",
                    "manual_submission_understood",
                }
            ),
        )


def test_same_case_identifier_in_a_different_scope_has_a_different_review_digest():
    view = packet()
    foreign = replace(view, tenant_id="33333333-3333-4333-8333-333333333333")
    assert foreign.digest != view.digest
    with pytest.raises(IllegalTransition):
        foreign.review(
            expected_digest=view.digest,
            actor_id="owner",
            reviewed_at=NOW,
            acknowledgements=ACKS,
        )


def test_user_recorded_source_does_not_establish_official_application_requirements():
    view = replace(
        packet(),
        requirements=replace(
            requirements(),
            source_pin=ApplicationSourcePin("application-source:user:1", "e" * 64, "user_recorded"),
        ),
    )
    assert view.ready_for_final_review is False
    assert view.missing_items == ("official_requirements_source",)
    with pytest.raises(IllegalTransition):
        view.review(
            expected_digest=view.digest,
            actor_id="owner",
            reviewed_at=NOW,
            acknowledgements=ACKS,
        )
