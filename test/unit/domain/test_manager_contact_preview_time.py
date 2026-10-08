"""Domain preview regression only; not actual current-source/approval/effect proof."""

import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue
from src.domain.services.manager_contact_preview import (
    ManagerContactApprovalPreview,
    parse_manager_contact_approval_payload,
)

from test.unit.domain.test_manager_contact_preview import NOW, contact, prepare, preview

GOLDEN = json.loads(
    (Path(__file__).parents[2] / "fixtures/manager-contact-preview-v1.json").read_text(
        encoding="utf-8"
    )
)


def v2(at=NOW + timedelta(minutes=20)):
    return replace(preview(), contact=replace(contact(), followup_count=1, followup_at=at))


def test_exact_reviewed_followup_instant_is_in_public_private_and_action_summary():
    p = v2()
    fields = prepare(p).stager_fields()
    assert p.to_payload()["schema_version"] == 2
    assert fields["manager_contact_preview"]["schema_version"] == 2
    assert (
        fields["manager_contact_preview"]["contact"]["followup_at"]
        == (NOW + timedelta(minutes=20)).isoformat()
    )
    assert fields["preview_ref"].startswith("manager-contact:v2:sha256:")
    assert (NOW + timedelta(minutes=20)).isoformat() in fields["action_preview"]
    assert parse_manager_contact_approval_payload(
        fields["manager_contact_preview"], fields["manager_contact_semantic_hash"]
    ) == ManagerContactApprovalPreview.from_private(p)


def test_changed_followup_instant_requires_new_public_and_private_hashes():
    one, two = v2(), v2(NOW + timedelta(minutes=21))
    assert one.private_snapshot_hash != two.private_snapshot_hash
    assert prepare(one).public_preview.semantic_hash != prepare(two).public_preview.semantic_hash
    assert (
        prepare(one).stager_fields()["action_preview"]
        != prepare(two).stager_fields()["action_preview"]
    )


def test_absent_optional_time_preserves_old_exact_bytes_hash_and_summary():
    new = preview()
    assert new.to_payload() == GOLDEN["private_payload"]
    assert new.private_snapshot_hash == GOLDEN["private_hash"]
    new_public = ManagerContactApprovalPreview.from_private(new)
    assert new_public.to_payload() == GOLDEN["public_payload"]
    assert new_public.semantic_hash == GOLDEN["public_hash"]
    assert new_public.action_preview == GOLDEN["action_preview"]


@pytest.mark.parametrize("at", [NOW, NOW + timedelta(hours=1), NOW.replace(tzinfo=None), "later"])
def test_followup_instant_must_be_aware_and_inside_its_reviewed_window(at):
    with pytest.raises(InvalidValue):
        v2(at)


def test_zero_followup_cannot_carry_an_explicit_due_time():
    with pytest.raises(InvalidValue):
        replace(contact(), followup_at=NOW + timedelta(minutes=20))


def test_v2_label_on_a_legacy_payload_is_not_accepted():
    public = ManagerContactApprovalPreview.from_private(preview())
    payload = public.to_payload() | {"schema_version": 2}
    with pytest.raises(InvalidValue):
        parse_manager_contact_approval_payload(payload, public.semantic_hash)


def test_tampered_explicit_time_with_old_hash_is_denied():
    public = ManagerContactApprovalPreview.from_private(v2())
    payload = public.to_payload()
    payload["contact"]["followup_at"] = (NOW + timedelta(minutes=21)).isoformat()
    with pytest.raises(ManagerContractConflict):
        parse_manager_contact_approval_payload(payload, public.semantic_hash)
