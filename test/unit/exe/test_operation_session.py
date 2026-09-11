from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest
from src.domain.entities.operation_session import (
    EvidenceKind,
    OperationEvidence,
    OperationEvidenceRule,
    OperationItemDefinition,
    OperationItemResult,
    OperationItemStatus,
    OperationKind,
    OperationSession,
    OperationSessionState,
    OperationTemplate,
)
from src.domain.errors import IllegalTransition, InvalidValue

NOW = datetime(2026, 7, 14, 9, tzinfo=UTC)


def _template(*, version: int = 1, label: str = "냉장고 온도 확인") -> OperationTemplate:
    return OperationTemplate(
        template_id=str(uuid4()),
        tenant_id=str(uuid4()),
        store_id=str(uuid4()),
        operation_kind=OperationKind.OPEN,
        version=version,
        effective_from=NOW,
        timezone="Asia/Seoul",
        calendar_rule="business-day",
        items=(
            OperationItemDefinition(
                item_id="fridge-temperature",
                label=label,
                required_role="staff",
                due_offset_minutes=30,
                severity_on_miss="critical",
                evidence_rule=OperationEvidenceRule(
                    allowed_kinds=(EvidenceKind.PHOTO, EvidenceKind.ACKNOWLEDGMENT),
                    minimum_count=2,
                    acknowledgment_required=True,
                ),
                privacy_class="internal",
            ),
        ),
        created_by="owner:1",
    )


def _session(template: OperationTemplate | None = None) -> OperationSession:
    template = template or _template()
    return OperationSession.schedule(
        session_id=str(uuid4()),
        template=template,
        business_date=date(2026, 7, 14),
        due_at=NOW + timedelta(hours=1),
        now=NOW,
        assignments=(("fridge-temperature", "staff:1"),),
    )


def _evidence(kind: EvidenceKind, suffix: str) -> OperationEvidence:
    return OperationEvidence(
        evidence_ref=f"evidence:{suffix}",
        kind=kind,
        submitted_by="staff:1",
        observed_at=NOW + timedelta(minutes=5),
        received_at=NOW + timedelta(minutes=6),
        content_sha256="a" * 64,
    )


def _result(
    *, confidence: float = 0.95, status: OperationItemStatus = OperationItemStatus.DONE
) -> OperationItemResult:
    return OperationItemResult(
        item_id="fridge-temperature",
        assignee_id="staff:1",
        status=status,
        evidence=(
            _evidence(EvidenceKind.PHOTO, "photo:1"),
            _evidence(EvidenceKind.ACKNOWLEDGMENT, "ack:1"),
        ),
        deterministic_check_refs=("check:sha256:ok",),
        vision_judgment_ref="vision:judgment:1",
        vision_confidence=confidence,
        override_ref=None,
        submitted_at=NOW + timedelta(minutes=6),
    )


def test_session_freezes_template_version_and_content_digest() -> None:
    template = _template()
    session = _session(template)
    changed = _template(version=2, label="변경된 기준")

    assert session.template_version == 1
    assert session.template_sha256 == template.content_sha256
    assert session.template_sha256 != changed.content_sha256
    assert session.dedupe_key == (
        template.tenant_id,
        template.store_id,
        OperationKind.OPEN,
        date(2026, 7, 14),
        template.template_id,
        1,
        None,
    )


def test_low_confidence_vision_cannot_silently_complete_item() -> None:
    session = _session().open(now=NOW + timedelta(minutes=1))

    with pytest.raises(InvalidValue, match="low-confidence"):
        session.record_result(
            result=_result(confidence=0.4),
            now=NOW + timedelta(minutes=7),
        )


def test_unavailable_vision_cannot_silently_complete_photo_item() -> None:
    session = _session().open(now=NOW + timedelta(minutes=1))
    result = _result()

    with pytest.raises(InvalidValue, match="unavailable vision"):
        session.record_result(
            result=OperationItemResult(
                **{
                    **result.__dict__,
                    "vision_judgment_ref": None,
                    "vision_confidence": None,
                }
            ),
            now=NOW + timedelta(minutes=7),
        )


def test_acknowledgments_cannot_substitute_for_required_photo_evidence() -> None:
    session = _session().open(now=NOW + timedelta(minutes=1))
    result = _result()

    with pytest.raises(InvalidValue, match="without a photo"):
        session.record_result(
            result=OperationItemResult(
                **{
                    **result.__dict__,
                    "evidence": (
                        _evidence(EvidenceKind.ACKNOWLEDGMENT, "ack:1"),
                        _evidence(EvidenceKind.ACKNOWLEDGMENT, "ack:2"),
                    ),
                }
            ),
            now=NOW + timedelta(minutes=7),
        )


def test_missing_evidence_or_acknowledgment_cannot_complete_item() -> None:
    session = _session().open(now=NOW + timedelta(minutes=1))
    result = _result()

    with pytest.raises(InvalidValue, match="insufficient evidence"):
        session.record_result(
            result=OperationItemResult(
                **{
                    **result.__dict__,
                    "evidence": (_evidence(EvidenceKind.PHOTO, "photo:1"),),
                    "vision_judgment_ref": None,
                    "vision_confidence": None,
                }
            ),
            now=NOW + timedelta(minutes=7),
        )


def test_close_requires_every_frozen_item_done_or_manager_waived() -> None:
    session = _session().open(now=NOW + timedelta(minutes=1))
    with pytest.raises(IllegalTransition, match="completion contract"):
        session._advance(
            NOW + timedelta(minutes=2), lifecycle=OperationSessionState.EXCEPTION
        ).close(now=NOW + timedelta(minutes=3))

    completed = session.record_result(
        result=_result(),
        now=NOW + timedelta(minutes=7),
    )
    closed = completed.close(now=NOW + timedelta(minutes=8))

    assert closed.lifecycle is OperationSessionState.CLOSED
    assert closed.closed_at == NOW + timedelta(minutes=8)
    assert closed.exception_item_ids == ()
    assert closed.external_effect_count == 0


def test_manager_waiver_requires_explicit_append_only_audit_reference() -> None:
    session = _session().open(now=NOW + timedelta(minutes=1))
    base = _result(status=OperationItemStatus.WAIVED)
    with pytest.raises(InvalidValue, match="override"):
        session.record_result(
            result=OperationItemResult(
                **{
                    **base.__dict__,
                    "evidence": (),
                    "vision_judgment_ref": None,
                    "vision_confidence": None,
                }
            ),
            now=NOW + timedelta(minutes=7),
        )

    waived = session.record_result(
        result=OperationItemResult(
            **{
                **base.__dict__,
                "evidence": (),
                "vision_judgment_ref": None,
                "vision_confidence": None,
                "override_ref": "audit:manager-waiver:1",
            }
        ),
        now=NOW + timedelta(minutes=7),
    )
    assert waived.item_results[0].status is OperationItemStatus.WAIVED
    assert waived.item_results[0].override_ref == "audit:manager-waiver:1"


def test_reassignment_resets_prior_result_and_preserves_audit_reference() -> None:
    session = _session().open(now=NOW + timedelta(minutes=1))
    completed = session.record_result(result=_result(), now=NOW + timedelta(minutes=7))

    reassigned = completed.reassign(
        item_id="fridge-temperature",
        assignee_id="staff:2",
        manager_audit_ref="audit:reassignment:1",
        now=NOW + timedelta(minutes=8),
    )

    item = reassigned.item_results[0]
    assert reassigned.lifecycle is OperationSessionState.COLLECTING
    assert item.assignee_id == "staff:2"
    assert item.status is OperationItemStatus.MISSING
    assert item.evidence == ()
    assert item.deterministic_check_refs == ("audit:reassignment:1",)


def test_terminal_session_rejects_late_mutation() -> None:
    session = _session().cancel(reason_ref="audit:holiday:1", now=NOW + timedelta(minutes=1))

    with pytest.raises(IllegalTransition):
        session.open(now=NOW + timedelta(minutes=2))
    with pytest.raises(IllegalTransition):
        session.reassign(
            item_id="fridge-temperature",
            assignee_id="staff:2",
            manager_audit_ref="audit:reassign:2",
            now=NOW + timedelta(minutes=2),
        )
