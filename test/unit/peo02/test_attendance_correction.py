from __future__ import annotations

from datetime import UTC, datetime

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.attendance_correction import (
    AttendanceCorrectionEvent,
    AttendanceCorrectionState,
    transition_attendance_correction,
)
from src.domain.value_objects.manager import EffectCapability
from src.infrastructure.api.operations import _payroll_close_envelope


def test_correction_and_dispute_lifecycle_is_append_only_and_reviewed() -> None:
    assert (
        transition_attendance_correction(None, AttendanceCorrectionEvent.REQUESTED)
        is AttendanceCorrectionState.PENDING
    )
    assert (
        transition_attendance_correction(
            AttendanceCorrectionState.PENDING, AttendanceCorrectionEvent.APPROVED
        )
        is AttendanceCorrectionState.APPROVED
    )
    assert (
        transition_attendance_correction(
            AttendanceCorrectionState.APPROVED, AttendanceCorrectionEvent.DISPUTED
        )
        is AttendanceCorrectionState.DISPUTED
    )
    assert (
        transition_attendance_correction(
            AttendanceCorrectionState.DISPUTED, AttendanceCorrectionEvent.REJECTED
        )
        is AttendanceCorrectionState.REJECTED
    )


def test_invalid_correction_transition_fails_closed() -> None:
    with pytest.raises(InvalidValue, match="invalid attendance correction transition"):
        transition_attendance_correction(
            AttendanceCorrectionState.WITHDRAWN, AttendanceCorrectionEvent.APPROVED
        )


def _reviewed_rules() -> tuple[dict[str, object], list[dict[str, object]]]:
    reviewed_at = datetime(2026, 1, 2, tzinfo=UTC)
    rate = {
        "id": "rate-1",
        "effective_from": "2026-01-01",
        "effective_to": "2026-12-31",
        "reviewed_at": reviewed_at,
        "approval_file_sha256": "a" * 64,
        "review_target_sha256": "b" * 64,
        "reviewer_key_id": "labor-reviewer",
        "reviewed_by": "independent-labor-expert",
    }
    holidays = [
        {
            "id": "holiday-1",
            "reviewed_at": reviewed_at,
            "approval_file_sha256": "a" * 64,
            "review_target_sha256": "b" * 64,
            "reviewer_key_id": "labor-reviewer",
            "reviewed_by": "independent-labor-expert",
        }
    ]
    return rate, holidays


def test_unsigned_payroll_close_hides_amounts_and_never_claims_completion() -> None:
    rate, holidays = _reviewed_rules()
    projection = _payroll_close_envelope(
        store_id="aaaaaaaa-1111-1111-1111-111111111111",
        month="2026-06",
        attendance=[],
        corrections=[],
        payslips=[
            {
                "id": "11111111-1111-1111-1111-111111111111",
                "staff_id": "staff-1",
                "month": "2026-06",
                "items": '{"base":80000}',
                "deductions": '{"insurance":8000}',
                "gross": 80000,
                "net": 72000,
                "rule_ref": "rule:lab01",
            }
        ],
        rate_row=rate,
        holiday_rows=holidays,
        signed_requirements={
            "lab01_calc_accuracy": False,
            "lab01_eligibility_exposure": False,
        },
        as_of=datetime(2026, 6, 30, tzinfo=UTC),
    )

    assert projection.effect_capability is EffectCapability.BLOCKED
    assert projection.data["expert_readiness"]["independent_expert_signoff"] is False
    assert "gross" not in projection.data["drafts"][0]
    assert projection.data["payment_or_filing_performed"] is False


def test_exact_signed_rules_expose_only_a_review_draft() -> None:
    rate, holidays = _reviewed_rules()
    projection = _payroll_close_envelope(
        store_id="aaaaaaaa-1111-1111-1111-111111111111",
        month="2026-06",
        attendance=[],
        corrections=[],
        payslips=[
            {
                "id": "11111111-1111-1111-1111-111111111111",
                "staff_id": "staff-1",
                "month": "2026-06",
                "items": '{"base":80000}',
                "deductions": "{}",
                "gross": 80000,
                "net": 80000,
                "rule_ref": "rule:lab01",
            }
        ],
        rate_row=rate,
        holiday_rows=holidays,
        signed_requirements={
            "lab01_calc_accuracy": True,
            "lab01_eligibility_exposure": True,
        },
        signed_review_target_sha256="b" * 64,
        signed_approval_file_sha256="a" * 64,
        signed_reviewer_key_id="labor-reviewer",
        signed_reviewed_by="independent-labor-expert",
        as_of=datetime(2026, 6, 30, tzinfo=UTC),
    )

    assert projection.effect_capability is EffectCapability.READ_ONLY
    assert projection.data["drafts"][0]["gross"] == 80000
    assert projection.data["drafts"][0]["draft"] is True
    assert projection.data["drafts"][0]["external_effect"] is False


def test_signed_review_does_not_unlock_different_persisted_rule_digests() -> None:
    rate, holidays = _reviewed_rules()
    projection = _payroll_close_envelope(
        store_id="aaaaaaaa-1111-1111-1111-111111111111",
        month="2026-06",
        attendance=[],
        corrections=[],
        payslips=[],
        rate_row=rate,
        holiday_rows=holidays,
        signed_requirements={
            "lab01_calc_accuracy": True,
            "lab01_eligibility_exposure": True,
        },
        signed_review_target_sha256="c" * 64,
        signed_approval_file_sha256="a" * 64,
        signed_reviewer_key_id="labor-reviewer",
        signed_reviewed_by="independent-labor-expert",
        as_of=datetime(2026, 6, 30, tzinfo=UTC),
    )

    assert projection.effect_capability is EffectCapability.BLOCKED
    assert projection.data["expert_readiness"]["independent_expert_signoff"] is False
    assert "approved_rate_or_holiday_provenance_missing" in projection.data["blockers"]


def test_approved_correction_blocks_unversioned_legacy_draft_amounts() -> None:
    rate, holidays = _reviewed_rules()
    projection = _payroll_close_envelope(
        store_id="aaaaaaaa-1111-1111-1111-111111111111",
        month="2026-06",
        attendance=[],
        corrections=[
            {
                "id": "22222222-2222-2222-2222-222222222222",
                "staff_id": "staff-1",
                "correction_version": 2,
                "correction_state": "approved",
                "correction_observed_at": datetime(2026, 6, 29, tzinfo=UTC),
            }
        ],
        payslips=[
            {
                "id": "11111111-1111-1111-1111-111111111111",
                "staff_id": "staff-1",
                "month": "2026-06",
                "items": '{"base":80000}',
                "deductions": "{}",
                "gross": 80000,
                "net": 80000,
                "rule_ref": "rule:lab01",
            }
        ],
        rate_row=rate,
        holiday_rows=holidays,
        signed_requirements={
            "lab01_calc_accuracy": True,
            "lab01_eligibility_exposure": True,
        },
        signed_review_target_sha256="b" * 64,
        signed_approval_file_sha256="a" * 64,
        signed_reviewer_key_id="labor-reviewer",
        signed_reviewed_by="independent-labor-expert",
        as_of=datetime(2026, 6, 30, tzinfo=UTC),
    )

    assert projection.effect_capability is EffectCapability.BLOCKED
    assert projection.data["state"] == "blocked_recalculation_required"
    assert "gross" not in projection.data["drafts"][0]
    assert projection.data["approved_corrections_applied_to_draft"] is False
