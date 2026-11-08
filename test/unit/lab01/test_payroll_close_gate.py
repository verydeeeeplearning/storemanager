"""급여 마감 게이팅 판정 계약 — 진단 #21 도메인 추출분.

LAB-01은 독립 노무 전문가 서명 전까지 fail-closed여야 하는 표면이라, 이 판정이
곧 안전 경계다. 부분 서명·해시 불일치·미해결 정정이 각각 금액 노출을 막는지 고정한다.
"""

from __future__ import annotations

from src.domain.interfaces.ports import Row
from src.domain.services.payroll_close_gate import (
    REVIEW_STATUS_PENDING_REVIEW,
    REVIEW_STATUS_RECALCULATION_REQUIRED,
    REVIEW_STATUS_VERIFIED,
    WARNING_APPROVED_CORRECTION_UNBOUND,
    WARNING_CORRECTION_UNRESOLVED,
    approved_corrections,
    evaluate_payroll_close_gate,
    payslip_warning_codes,
    unresolved_corrections,
)

REQUIREMENTS = ("lab01_calc_accuracy", "lab01_eligibility_exposure")
TARGET = "a" * 64
APPROVAL = "b" * 64
KEY_ID = "reviewer-key-1"
REVIEWER = "노무법인 A"


def _signed_rule_row(**overrides: object) -> Row:
    row: Row = {
        "review_target_sha256": TARGET,
        "approval_file_sha256": APPROVAL,
        "reviewer_key_id": KEY_ID,
        "reviewed_by": REVIEWER,
    }
    row.update(overrides)
    return row


def _gate(**overrides: object) -> object:
    kwargs: dict[str, object] = {
        "required_requirements": REQUIREMENTS,
        "signed_requirements": dict.fromkeys(REQUIREMENTS, True),
        "rate_row": _signed_rule_row(),
        "holiday_rows": [_signed_rule_row()],
        "corrections": [],
        "has_payslips": True,
        "signed_review_target_sha256": TARGET,
        "signed_approval_file_sha256": APPROVAL,
        "signed_reviewer_key_id": KEY_ID,
        "signed_reviewed_by": REVIEWER,
    }
    kwargs.update(overrides)
    return evaluate_payroll_close_gate(**kwargs)  # type: ignore[arg-type]


class TestFullySignedPath:
    def test_all_signed_and_matching_exposes_amounts(self) -> None:
        gate = _gate()
        assert gate.expert_ready is True  # type: ignore[attr-defined]
        assert gate.persisted_rules_ready is True  # type: ignore[attr-defined]
        assert gate.amounts_exposable is True  # type: ignore[attr-defined]
        assert gate.review_status == REVIEW_STATUS_VERIFIED  # type: ignore[attr-defined]


class TestFailClosedOnMissingSignature:
    def test_partial_requirement_signature_blocks(self) -> None:
        gate = _gate(signed_requirements={REQUIREMENTS[0]: True})
        assert gate.expert_ready is False  # type: ignore[attr-defined]
        assert gate.amounts_exposable is False  # type: ignore[attr-defined]
        assert gate.review_status == REVIEW_STATUS_PENDING_REVIEW  # type: ignore[attr-defined]

    def test_requirement_status_tracks_each_requirement(self) -> None:
        gate = _gate(signed_requirements={REQUIREMENTS[0]: True})
        assert gate.requirement_status == {  # type: ignore[attr-defined]
            REQUIREMENTS[0]: True,
            REQUIREMENTS[1]: False,
        }

    def test_missing_rate_row_blocks(self) -> None:
        assert _gate(rate_row=None).persisted_rules_ready is False  # type: ignore[attr-defined]

    def test_missing_holiday_rows_blocks(self) -> None:
        assert _gate(holiday_rows=[]).persisted_rules_ready is False  # type: ignore[attr-defined]

    def test_unsigned_bundle_blocks_even_with_persisted_rules(self) -> None:
        assert _gate(signed_review_target_sha256=None).persisted_rules_ready is False  # type: ignore[attr-defined]


class TestHashMismatchIsFailClosed:
    def test_rate_row_target_mismatch_blocks(self) -> None:
        gate = _gate(rate_row=_signed_rule_row(review_target_sha256="c" * 64))
        assert gate.persisted_rules_ready is False  # type: ignore[attr-defined]

    def test_rate_row_reviewer_mismatch_blocks(self) -> None:
        gate = _gate(rate_row=_signed_rule_row(reviewed_by="다른 검토자"))
        assert gate.persisted_rules_ready is False  # type: ignore[attr-defined]

    def test_any_holiday_row_mismatch_blocks_whole_bundle(self) -> None:
        gate = _gate(
            holiday_rows=[_signed_rule_row(), _signed_rule_row(approval_file_sha256="d" * 64)]
        )
        assert gate.persisted_rules_ready is False  # type: ignore[attr-defined]


class TestApprovedCorrectionProvenance:
    def test_approved_correction_with_payslips_hides_amounts(self) -> None:
        gate = _gate(corrections=[{"correction_state": "approved", "staff_id": "s1"}])
        assert gate.approved_corrections_unproven is True  # type: ignore[attr-defined]
        assert gate.amounts_exposable is False  # type: ignore[attr-defined]
        assert gate.review_status == REVIEW_STATUS_RECALCULATION_REQUIRED  # type: ignore[attr-defined]

    def test_approved_correction_without_payslips_is_not_unproven(self) -> None:
        gate = _gate(
            corrections=[{"correction_state": "approved", "staff_id": "s1"}], has_payslips=False
        )
        assert gate.approved_corrections_unproven is False  # type: ignore[attr-defined]
        assert gate.amounts_exposable is True  # type: ignore[attr-defined]

    def test_pending_correction_does_not_trigger_recalculation_status(self) -> None:
        gate = _gate(corrections=[{"correction_state": "pending", "staff_id": "s1"}])
        assert gate.approved_corrections_unproven is False  # type: ignore[attr-defined]


class TestAppliedCorrectionSet:
    """The drafts' own record of applied corrections replaces the blanket hiding rule."""

    def test_amounts_are_exposable_when_the_drafts_applied_exactly_the_approved_set(self) -> None:
        gate = _gate(
            corrections=[{"id": "c1", "correction_state": "approved", "staff_id": "s1"}],
            applied_correction_ids=["c1"],
        )
        assert gate.approved_corrections_unproven is False  # type: ignore[attr-defined]
        assert gate.amounts_exposable is True  # type: ignore[attr-defined]

    def test_a_newly_approved_correction_the_drafts_did_not_apply_hides_amounts(self) -> None:
        gate = _gate(
            corrections=[
                {"id": "c1", "correction_state": "approved", "staff_id": "s1"},
                {"id": "c2", "correction_state": "approved", "staff_id": "s1"},
            ],
            applied_correction_ids=["c1"],
        )
        assert gate.approved_corrections_unproven is True  # type: ignore[attr-defined]
        assert gate.amounts_exposable is False  # type: ignore[attr-defined]

    def test_a_correction_the_drafts_applied_but_that_is_no_longer_approved_hides_amounts(
        self,
    ) -> None:
        gate = _gate(
            corrections=[{"id": "c1", "correction_state": "disputed", "staff_id": "s1"}],
            applied_correction_ids=["c1"],
        )
        assert gate.approved_corrections_unproven is True  # type: ignore[attr-defined]
        assert gate.amounts_exposable is False  # type: ignore[attr-defined]

    def test_drafts_that_applied_nothing_are_fine_when_nothing_is_approved(self) -> None:
        gate = _gate(
            corrections=[{"id": "c1", "correction_state": "pending", "staff_id": "s1"}],
            applied_correction_ids=[],
        )
        assert gate.approved_corrections_unproven is False  # type: ignore[attr-defined]


class TestCorrectionPartitionAndWarnings:
    def test_unresolved_covers_pending_and_disputed_only(self) -> None:
        rows: list[Row] = [
            {"correction_state": "pending", "staff_id": "s1"},
            {"correction_state": "disputed", "staff_id": "s2"},
            {"correction_state": "approved", "staff_id": "s3"},
            {"correction_state": "withdrawn", "staff_id": "s4"},
        ]
        assert [r["staff_id"] for r in unresolved_corrections(rows)] == ["s1", "s2"]
        assert [r["staff_id"] for r in approved_corrections(rows)] == ["s3"]

    def test_warnings_are_scoped_to_the_staff_member(self) -> None:
        unresolved: list[Row] = [{"staff_id": "s1"}]
        approved: list[Row] = [{"staff_id": "s2"}]
        assert payslip_warning_codes("s1", unresolved=unresolved, approved=approved) == (
            WARNING_CORRECTION_UNRESOLVED,
        )
        assert payslip_warning_codes("s2", unresolved=unresolved, approved=approved) == (
            WARNING_APPROVED_CORRECTION_UNBOUND,
        )
        assert payslip_warning_codes("s3", unresolved=unresolved, approved=approved) == ()

    def test_both_warnings_keep_declaration_order(self) -> None:
        assert payslip_warning_codes(
            "s1", unresolved=[{"staff_id": "s1"}], approved=[{"staff_id": "s1"}]
        ) == (WARNING_CORRECTION_UNRESOLVED, WARNING_APPROVED_CORRECTION_UNBOUND)
