"""K09 exact contact scope and the existing stager's immutable preview boundary."""

import hashlib
import json
from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime, timedelta, timezone
from uuid import UUID

import pytest
from src.domain.entities.manager_next_action import (
    ManagerActionAdmission,
    ManagerActionBasis,
    ManagerNextAction,
    NextActionKind,
    NextActionSubjectKind,
)
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ManagerWorkScope,
    ResponsibilityPolicyBinding,
)
from src.domain.errors import CrossTenantAccess, InvalidValue, PermissionDenied
from src.domain.services.manager_contact_preview import (
    ContactChannel,
    ContactPurpose,
    ContactScope,
    ContactSender,
    ContactSenderKind,
    ManagerContactPreview,
    SelectedContactDecision,
    prepare_manager_contact_stager_preview,
    validate_manager_contact_review,
)
from src.domain.value_objects.approval import canonical_payload_hash

NOW = datetime(2026, 10, 5, 9, tzinfo=UTC)


def uid(number):
    return str(UUID(int=number))


def decision():
    return ManagerNextAction(
        decision_id=uid(4),
        scope=ManagerWorkScope(uid(1), uid(2)),
        subject_kind=NextActionSubjectKind.CASE,
        subject_id=uid(3),
        subject_version=7,
        decision_version=2,
        stop_epoch=0,
        action_kind=NextActionKind.PROPOSE_ACTION,
        capability_ref="mgr01",
        business_capability_ref="peo01",
        basis=(
            ManagerActionBasis(
                "source:schedule:7", 7, NOW - timedelta(minutes=1), NOW + timedelta(hours=1)
            ),
        ),
        policy=ResponsibilityPolicyBinding("policy:reviewed", 4, "a" * 64),
        compiled_authorization_digest="sha256:" + "b" * 64,
        toolset_digest="c" * 64,
        runtime_artifact_ref="artifact:manager-schedule-v1",
        producer_run_id=uid(5),
        producer_run_version=3,
        model_ref="model:pinned",
        prompt_ref="prompt:pinned",
        executable_digest="sha256:" + "d" * 64,
        created_at=NOW,
        expected_result_ref="expected:staff-answer",
        reason_code="contact_proposed",
        confidence_basis="synthetic canonical schedule evidence",
    )


def selected():
    return SelectedContactDecision(decision(), 3, ManagerActionAdmission.ALLOWED)


def contact():
    return ContactScope(
        purpose=ContactPurpose.TRANSACTIONAL_INFORMATION,
        recipient_ids=(uid(10), uid(11)),
        channel=ContactChannel.APP,
        message="합성 근무 문의입니다. 앱에서 확인해 주세요.",
        window_start=NOW,
        window_end=NOW + timedelta(hours=1),
        initial_count=1,
        followup_count=0,
        sender=ContactSender(ContactSenderKind.SERVICE, uid(12)),
    )


def preview():
    return ManagerContactPreview(selected(), contact(), NOW, NOW + timedelta(minutes=30))


def prepare(value=None, *, current=None, current_contact=None, at=NOW, limit=4500):
    value = value or preview()
    return prepare_manager_contact_stager_preview(
        preview=value,
        current_selected=current or value.selected,
        current_contact=current_contact or value.contact,
        at=at,
        max_action_preview_chars=limit,
    )


@pytest.mark.parametrize(
    "change",
    [
        {"purpose": ContactPurpose.ADVERTISEMENT},
        {"recipient_ids": (uid(10), uid(13))},
        {"message": "변경된 합성 안내"},
        {"window_start": NOW + timedelta(minutes=1)},
        {"window_end": NOW + timedelta(hours=2)},
        {"initial_count": 2},
        {"followup_count": 1},
        {"sender": ContactSender(ContactSenderKind.HUMAN, uid(12))},
        {"sender": ContactSender(ContactSenderKind.SERVICE, uid(14))},
    ],
)
def test_every_material_contact_change_requires_new_semantic_and_stager_review(change):
    original = preview()
    changed = replace(original, contact=replace(original.contact, **change))
    assert changed.private_snapshot_hash != original.private_snapshot_hash
    assert (
        prepare(changed).stager_fields()["preview_ref"]
        != prepare(original).stager_fields()["preview_ref"]
    )
    with pytest.raises(ManagerContractConflict):
        prepare(original, current_contact=changed.contact)


@pytest.mark.parametrize(
    "change",
    [
        {"scope": ManagerWorkScope(uid(1), uid(22))},
        {"subject_id": uid(23)},
        {"subject_version": 8},
        {"decision_id": uid(24)},
        {"decision_version": 3},
        {"policy": ResponsibilityPolicyBinding("policy:changed", 5, "e" * 64)},
        {"compiled_authorization_digest": "sha256:" + "e" * 64},
        {"toolset_digest": "e" * 64},
        {"runtime_artifact_ref": "artifact:changed"},
        {"executable_digest": "sha256:" + "e" * 64},
        {"model_ref": "model:changed"},
        {"prompt_ref": "prompt:changed"},
        {"basis": (ManagerActionBasis("source:schedule:8", 8, NOW, NOW + timedelta(hours=1)),)},
    ],
)
def test_selected_decision_case_basis_policy_and_runtime_pins_are_all_bound(change):
    original = preview()
    current = replace(original.selected, decision=replace(original.selected.decision, **change))
    assert (
        replace(original, selected=current).private_snapshot_hash != original.private_snapshot_hash
    )
    with pytest.raises(ManagerContractConflict):
        prepare(original, current=current)


def test_current_head_change_and_cross_tenant_snapshot_cannot_reuse_old_review():
    with pytest.raises(ManagerContractConflict):
        prepare(current=replace(selected(), head_version=4))
    current = replace(
        selected(), decision=replace(decision(), scope=ManagerWorkScope(uid(21), uid(2)))
    )
    with pytest.raises(CrossTenantAccess):
        prepare(current=current)


def test_payload_keeps_actual_manager_next_action_provenance_and_canonical_hash():
    value = preview()
    payload = value.to_payload()
    assert payload["schema_version"] == 1
    assert payload["selected_manager"]["head_version"] == 3
    frozen = payload["selected_manager"]["decision"]
    assert frozen["subject_version"] == 7 and frozen["policy"]["content_hash"] == "a" * 64
    assert frozen["basis"][0]["evidence_ref"] == "source:schedule:7"
    assert frozen["business_capability_ref"] == "peo01"
    assert (
        frozen["producer_run_id"] == uid(5) and frozen["executable_digest"] == "sha256:" + "d" * 64
    )
    assert json.loads(json.dumps(payload)) == payload
    assert value.private_snapshot_hash == canonical_payload_hash(payload)


def test_stager_enrichment_uses_existing_fields_without_inventing_effect_authority():
    projection = prepare()
    fields = projection.stager_fields()
    assert set(fields) == {
        "preview_ref",
        "action_preview",
        "store_id",
        "execute_before",
        "manager_contact_preview",
        "manager_contact_semantic_hash",
    }
    assert (
        fields["preview_ref"]
        == f"manager-contact:v1:sha256:{projection.public_preview.semantic_hash}"
    )
    assert fields["execute_before"] == preview().review_expires_at.isoformat()
    assert fields["store_id"] == uid(2)
    assert json.loads(projection.preview_json) == projection.public_preview.to_payload()
    assert (
        hashlib.sha256(projection.preview_json.encode()).hexdigest()
        == projection.public_preview.semantic_hash
    )
    assert (
        "거래 안내" in projection.action_preview and contact().message in projection.action_preview
    )
    assert all(recipient in projection.action_preview for recipient in contact().recipient_ids)
    assert uid(12) in projection.action_preview and "최초 1회" in projection.action_preview
    assert "후속 0회" in projection.action_preview
    assert not hasattr(projection, "approve") and not hasattr(projection, "dispatch")
    assert "payload_ref" not in fields and "requester_actor_id" not in fields


def test_changed_scope_flows_into_existing_stager_outer_hash_without_hash_substitution():
    def stager_hash(projection):
        # Actual stager uses the complete envelope and default ensure_ascii=True.
        outer = {
            "run_id": uid(30),
            "tool_name": "synthetic_contact",
            "action_preview": projection.action_preview,
            "category": "synthetic",
            "tier": "R2",
            "preview_ref": projection.stager_fields()["preview_ref"],
            "payload_ref": "source:immutable",
            "payload_hash": "f" * 64,
            "outbox_job_type": "capability_act",
            "outbox_idempotency_key": "synthetic:1",
            "aggregate_payload_hash": None,
            "execute_before": projection.stager_fields()["execute_before"],
            "store_id": uid(2),
            "required_approval_role": "tenant",
        }
        return hashlib.sha256(
            json.dumps(outer, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()

    first = prepare()
    changed = prepare(
        replace(preview(), contact=replace(contact(), purpose=ContactPurpose.ADVERTISEMENT))
    )
    assert stager_hash(first) != stager_hash(changed)
    assert stager_hash(first) != preview().private_snapshot_hash


def test_frozen_dtos_and_detached_payload_prevent_post_review_mutation():
    value = preview()
    with pytest.raises(FrozenInstanceError):
        value.contact.message = "changed"
    with pytest.raises(FrozenInstanceError):
        value.selected.decision.subject_version = 99
    before = value.private_snapshot_hash
    detached = value.to_payload()
    detached["contact"]["recipient_ids"].append(uid(99))
    detached["selected_manager"]["decision"]["policy"]["version"] = 99
    assert value.private_snapshot_hash == before


def test_utc_and_set_order_normalization_preserves_exact_identity():
    value = preview()
    kst = timezone(timedelta(hours=9))
    changed = replace(
        value,
        prepared_at=NOW.astimezone(kst),
        contact=replace(
            contact(),
            window_start=NOW.astimezone(kst),
            recipient_ids=tuple(reversed(contact().recipient_ids)),
        ),
    )
    assert (
        changed.prepared_at.tzinfo is UTC
        and changed.private_snapshot_hash == value.private_snapshot_hash
    )
    a = ManagerActionBasis("source:a", 1, NOW, NOW + timedelta(hours=1))
    b = ManagerActionBasis("source:b", 1, NOW, NOW + timedelta(hours=1))
    assert (
        replace(selected(), decision=replace(decision(), basis=(a, b))).to_payload()
        == replace(selected(), decision=replace(decision(), basis=(b, a))).to_payload()
    )


@pytest.mark.parametrize(
    "change",
    [
        {"recipient_ids": [uid(10)]},
        {"recipient_ids": ()},
        {"recipient_ids": (uid(10), uid(10))},
        {"recipient_ids": (UUID(int=10).hex,)},
        {"channel": "app"},
        {"channel": "kakao_alimtalk"},
        {"purpose": "advertisement"},
        {"message": "  "},
        {"initial_count": True},
        {"initial_count": 0},
        {"followup_count": -1},
        {"window_start": NOW.replace(tzinfo=None)},
        {"window_end": NOW},
    ],
)
def test_ambiguous_untyped_or_unsupported_contact_is_rejected(change):
    with pytest.raises(InvalidValue):
        replace(contact(), **change)


@pytest.mark.parametrize(
    "change",
    [
        {"subject_kind": NextActionSubjectKind.RESPONSIBILITY},
        {"subject_kind": NextActionSubjectKind.INTENT_DRAFT},
        {"stop_epoch": 1},
        {"scope": ManagerWorkScope(uid(1))},
        {"decision_id": UUID(int=4).hex},
    ],
)
def test_unassembled_responsibility_and_noncanonical_selected_binding_are_rejected(change):
    with pytest.raises((InvalidValue, PermissionDenied)):
        replace(selected(), decision=replace(decision(), **change))


@pytest.mark.parametrize(
    "admission", [ManagerActionAdmission.BLOCKED, ManagerActionAdmission.RECONCILIATION_ONLY]
)
def test_current_lifecycle_hold_never_becomes_a_new_contact_review(admission):
    with pytest.raises(PermissionDenied):
        prepare(current=replace(selected(), admission=admission))


def test_expiry_and_stale_basis_block_generation_without_reading_host_clock():
    with pytest.raises(ManagerContractConflict):
        prepare(at=NOW + timedelta(minutes=30))
    short = replace(decision().basis[0], stale_after=NOW + timedelta(minutes=2))
    value = replace(
        preview(), selected=replace(selected(), decision=replace(decision(), basis=(short,)))
    )
    with pytest.raises(ManagerContractConflict):
        prepare(value, at=NOW + timedelta(minutes=3))
    with pytest.raises(InvalidValue):
        prepare(at=NOW.replace(tzinfo=None))


def test_stager_bound_is_explicit_and_never_silently_truncates_contact_content():
    with pytest.raises(InvalidValue):
        prepare(limit=20)
    long = replace(preview(), contact=replace(contact(), message="합성 내용" * 1000))
    with pytest.raises(InvalidValue):
        prepare(long)
    with pytest.raises(TypeError):
        ContactScope(
            purpose=ContactPurpose.TRANSACTIONAL_INFORMATION,
            recipient_ids=(uid(10),),
            channel=ContactChannel.APP,
            message="합성",
        )


def test_validate_review_requires_real_typed_current_snapshots():
    class FakeEqual:
        def __eq__(self, other):
            return True

    with pytest.raises(InvalidValue):
        validate_manager_contact_review(
            preview(), current_selected=FakeEqual(), current_contact=contact(), at=NOW
        )


def test_public_approval_payload_keeps_exact_contact_and_only_opaque_decision_pins():
    projection = prepare()
    payload = json.loads(projection.preview_json)
    assert set(payload) == {
        "schema_version",
        "contact",
        "manager_binding",
        "prepared_at",
        "review_expires_at",
        "private_snapshot_hash",
    }
    assert payload["contact"] == contact().to_payload()
    binding = payload["manager_binding"]
    assert binding["decision_id"] == uid(4) and binding["head_version"] == 3
    assert binding["subject_version"] == 7 and binding["stop_epoch"] == 0
    serialized = json.dumps(payload)
    for private in (
        decision().confidence_basis,
        decision().reason_code,
        decision().model_ref,
        decision().prompt_ref,
        decision().basis[0].evidence_ref,
        decision().policy.policy_ref,
    ):
        assert private not in serialized
    fields = projection.stager_fields()
    assert fields["manager_contact_preview"] == payload
    assert fields["manager_contact_semantic_hash"] == canonical_payload_hash(payload)
    assert payload["private_snapshot_hash"] == preview().private_snapshot_hash


def test_persisted_public_payload_must_reconstruct_same_current_private_source():
    from src.domain.services.manager_contact_preview import (
        parse_manager_contact_approval_payload,
        validate_manager_contact_approval_source,
    )

    fields = prepare().stager_fields()
    parsed = parse_manager_contact_approval_payload(
        fields["manager_contact_preview"], fields["manager_contact_semantic_hash"]
    )
    validate_manager_contact_approval_source(
        parsed, current_selected=selected(), current_contact=contact(), at=NOW
    )
    changed = replace(
        selected(), decision=replace(decision(), confidence_basis="private source changed")
    )
    with pytest.raises(ManagerContractConflict):
        validate_manager_contact_approval_source(
            parsed, current_selected=changed, current_contact=contact(), at=NOW
        )
    altered = json.loads(json.dumps(fields["manager_contact_preview"]))
    altered["contact"]["followup_count"] = 1
    with pytest.raises(ManagerContractConflict):
        parse_manager_contact_approval_payload(altered, fields["manager_contact_semantic_hash"])
    with pytest.raises(InvalidValue):
        parse_manager_contact_approval_payload(
            {**fields["manager_contact_preview"], "private_reason": "leak"},
            fields["manager_contact_semantic_hash"],
        )


@pytest.mark.parametrize(
    "change",
    [
        {"schema_version": True},
        {"prepared_at": "2026-10-05T09:00:00"},
        {"private_snapshot_hash": "F" * 64},
        {"manager_binding": []},
        {"review_expires_at": "2026-10-05T09:30:00Z"},
    ],
)
def test_public_persisted_parser_refuses_noncanonical_or_ambiguous_storage(change):
    from src.domain.services.manager_contact_preview import parse_manager_contact_approval_payload

    fields = prepare().stager_fields()
    altered = {**fields["manager_contact_preview"], **change}
    with pytest.raises(InvalidValue):
        parse_manager_contact_approval_payload(altered, canonical_payload_hash(altered))
