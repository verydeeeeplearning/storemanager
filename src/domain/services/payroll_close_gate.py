"""급여 마감 게이팅 판정 (진단 #21 — api 레이어에서 추출).

"이 매장·이 달의 급여 마감 초안을 어디까지 노출해도 되는가"를 결정하는 순수 판정.
LAB-01은 독립 노무 전문가의 Ed25519 서명이 있어야 열리는 fail-closed 표면이므로,
이 판정이 곧 제품의 안전 경계다 — 서명 요건 충족·영속 규칙(요율/공휴일)의 서명 해시
일치·정정 미해결 여부를 종합해 금액 노출 가부와 검토 상태를 정한다.

DTO 조립(FeatureEnvelopeDTO 등)과 영속 조회는 호출부(infrastructure/api)가 소유한다.
여기는 I/O 없이 인자로 받은 행(Row)만 계산한다.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from src.domain.interfaces.ports import Row

# 미해결로 간주해 마감을 막는 정정 상태.
UNRESOLVED_CORRECTION_STATES = frozenset({"pending", "disputed"})

REVIEW_STATUS_VERIFIED = "independent_review_verified"
REVIEW_STATUS_PENDING_REVIEW = "blocked_pending_independent_review"
REVIEW_STATUS_RECALCULATION_REQUIRED = "blocked_correction_recalculation_required"

WARNING_CORRECTION_UNRESOLVED = "attendance_correction_unresolved"
WARNING_APPROVED_CORRECTION_UNBOUND = "approved_correction_not_bound_to_this_draft"

#: 초안에 표기할 수 있는 검토 상태 **전체**. 화면은 이 어휘를 하나도 빠짐없이 번역해야
#: 한다 — 빠지면 점주가 `blocked_pending_independent_review` 같은 영문 은어를 본다.
#: 대조는 `test/harness/test_contract_enum_label_parity.py` 가 강제한다.
PAYROLL_REVIEW_STATUSES: tuple[str, ...] = (
    REVIEW_STATUS_PENDING_REVIEW,
    REVIEW_STATUS_RECALCULATION_REQUIRED,
    REVIEW_STATUS_VERIFIED,
)

#: 초안에 붙는 경고 코드 **전체**(선언 순서 = 부착 순서).
PAYSLIP_WARNING_CODES: tuple[str, ...] = (
    WARNING_CORRECTION_UNRESOLVED,
    WARNING_APPROVED_CORRECTION_UNBOUND,
)


@dataclass(frozen=True)
class PayrollCloseGate:
    """급여 마감 노출 경계 판정 결과."""

    requirement_status: Mapping[str, bool]
    """요건별 서명 충족 여부(요건명 정렬 순)."""

    persisted_rules_ready: bool
    """영속된 요율·공휴일 규칙이 서명된 검수 번들과 완전히 일치하는가."""

    expert_ready: bool
    """독립 전문가 검수가 모든 요건에 대해 완료되고 규칙까지 일치하는가."""

    approved_corrections_unproven: bool
    """승인된 정정이 있으나 초안이 그 정정에 묶였음을 증명할 수 없는 상태인가."""

    amounts_exposable: bool
    """급여 금액(gross/net 등)을 점주에게 노출해도 되는가."""

    review_status: str
    """초안에 표기할 검토 상태 코드."""


def _signature_bundle_matches(
    rate_row: Row | None,
    holiday_rows: Sequence[Row],
    *,
    review_target_sha256: str | None,
    approval_file_sha256: str | None,
    reviewer_key_id: str | None,
    reviewed_by: str | None,
) -> bool:
    """영속 규칙 행들이 서명된 검수 번들과 하나도 빠짐없이 일치하는지 확인한다.

    하나라도 어긋나면 fail-closed — 부분 일치는 통과가 아니다.
    """
    if not (
        rate_row
        and review_target_sha256
        and approval_file_sha256
        and reviewer_key_id
        and reviewed_by
        and holiday_rows
    ):
        return False
    if str(rate_row.get("review_target_sha256") or "") != review_target_sha256:
        return False
    if str(rate_row.get("approval_file_sha256") or "") != approval_file_sha256:
        return False
    if str(rate_row.get("reviewer_key_id") or "") != reviewer_key_id:
        return False
    if str(rate_row.get("reviewed_by") or "") != reviewed_by:
        return False
    return (
        {str(row.get("review_target_sha256") or "") for row in holiday_rows}
        == {review_target_sha256}
        and {str(row.get("approval_file_sha256") or "") for row in holiday_rows}
        == {approval_file_sha256}
        and {str(row.get("reviewer_key_id") or "") for row in holiday_rows} == {reviewer_key_id}
        and {str(row.get("reviewed_by") or "") for row in holiday_rows} == {reviewed_by}
    )


def evaluate_payroll_close_gate(
    *,
    required_requirements: Collection[str],
    signed_requirements: Mapping[str, bool],
    rate_row: Row | None,
    holiday_rows: Sequence[Row],
    corrections: Sequence[Row],
    has_payslips: bool,
    signed_review_target_sha256: str | None = None,
    signed_approval_file_sha256: str | None = None,
    signed_reviewer_key_id: str | None = None,
    signed_reviewed_by: str | None = None,
    applied_correction_ids: Collection[str] | None = None,
) -> PayrollCloseGate:
    """급여 마감 초안의 노출 경계를 판정한다(I/O 없음).

    `applied_correction_ids` 는 현재 명세서 revision 들이 입력에 반영한 정정이다. 주어지면 승인된
    정정 집합과 정확히 같을 때만 반영된 것으로 본다. 정정이 승인 뒤 이의로 바뀐 경우처럼 반영한
    정정이 더는 승인 상태가 아닐 때도 재계산이 필요하다. 주어지지 않으면 옛 규칙을 따른다.
    """
    requirement_status = {
        requirement: signed_requirements.get(requirement) is True
        for requirement in sorted(required_requirements)
    }
    persisted_rules_ready = _signature_bundle_matches(
        rate_row,
        holiday_rows,
        review_target_sha256=signed_review_target_sha256,
        approval_file_sha256=signed_approval_file_sha256,
        reviewer_key_id=signed_reviewer_key_id,
        reviewed_by=signed_reviewed_by,
    )
    expert_ready = all(requirement_status.values()) and persisted_rules_ready
    # 레거시 payslip은 정정 참조를 영속하지 않는다. 버전 있는 provenance가 생기기 전까지는
    # 승인된 정정이 하나라도 있으면 금액을 숨긴다(과거 계산이 그 정정을 반영했다는 증거 없음).
    if applied_correction_ids is None:
        approved_corrections_unproven = bool(
            has_payslips and any(row["correction_state"] == "approved" for row in corrections)
        )
    else:
        approved_ids = {
            str(row["id"]) for row in corrections if row["correction_state"] == "approved"
        }
        approved_corrections_unproven = bool(
            has_payslips and approved_ids != {str(item) for item in applied_correction_ids}
        )
    return PayrollCloseGate(
        requirement_status=requirement_status,
        persisted_rules_ready=persisted_rules_ready,
        expert_ready=expert_ready,
        approved_corrections_unproven=approved_corrections_unproven,
        amounts_exposable=expert_ready and not approved_corrections_unproven,
        review_status=(
            REVIEW_STATUS_RECALCULATION_REQUIRED
            if approved_corrections_unproven
            else (REVIEW_STATUS_VERIFIED if expert_ready else REVIEW_STATUS_PENDING_REVIEW)
        ),
    )


def unresolved_corrections(corrections: Sequence[Row]) -> list[Row]:
    """마감을 막는 미해결 정정(pending·disputed)만 추린다."""
    return [row for row in corrections if row["correction_state"] in UNRESOLVED_CORRECTION_STATES]


def approved_corrections(corrections: Sequence[Row]) -> list[Row]:
    return [row for row in corrections if row["correction_state"] == "approved"]


def payslip_warning_codes(
    staff_id: str,
    *,
    unresolved: Sequence[Row],
    approved: Sequence[Row],
) -> tuple[str, ...]:
    """해당 직원 초안에 붙일 경고 코드(선언 순서 고정).

    🔒 코드 목록은 `PAYSLIP_WARNING_CODES` 가 정본이고 여기서는 조건만 잇는다 —
       `strict=True` 라 한쪽에만 코드를 더하면 조립이 즉시 터진다. 어휘를 두 곳에 적으면
       화면 번역표가 조용히 낡는다.
    """
    conditions = (
        any(str(item["staff_id"]) == staff_id for item in unresolved),
        any(str(item["staff_id"]) == staff_id for item in approved),
    )
    return tuple(
        warning
        for condition, warning in zip(conditions, PAYSLIP_WARNING_CODES, strict=True)
        if condition
    )
