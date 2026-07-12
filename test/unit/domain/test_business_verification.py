"""사업자등록 fail-closed 검증 게이트 — 순수 도메인 결정 (§9-11).

valid+계속→PASS, 대표자/개업일 불일치→REJECT, 폐업/휴업→REJECT_CLOSED, degrade/미확인→
BLOCK_UNVERIFIED(자동통과 금지). 외부의존 0.
"""

from src.domain.services.business_verification import (
    VerificationOutcome,
    evaluate_business_verification,
)
from src.domain.value_objects.driver_data import BusinessRegistrationCheck

_TENANT = "11111111-1111-1111-1111-111111111111"


def _check(**kw) -> BusinessRegistrationCheck:
    base = dict(
        b_no="1234567890",
        valid=True,
        business_status="active",
        representative_match=True,
        start_date_match=True,
        tenant_id=_TENANT,
    )
    base.update(kw)
    return BusinessRegistrationCheck(**base)  # type: ignore[arg-type]


def test_valid_active_passes():
    decision = evaluate_business_verification(_check())
    assert decision.outcome is VerificationOutcome.PASS


def test_representative_mismatch_rejects():
    decision = evaluate_business_verification(_check(representative_match=False))
    assert decision.outcome is VerificationOutcome.REJECT


def test_start_date_mismatch_rejects():
    decision = evaluate_business_verification(_check(start_date_match=False))
    assert decision.outcome is VerificationOutcome.REJECT


def test_invalid_registration_rejects():
    decision = evaluate_business_verification(
        _check(valid=False, representative_match=None, start_date_match=None)
    )
    assert decision.outcome is VerificationOutcome.REJECT


def test_closed_business_rejected_closed():
    decision = evaluate_business_verification(_check(business_status="closed"))
    assert decision.outcome is VerificationOutcome.REJECT_CLOSED


def test_suspended_business_rejected_closed():
    decision = evaluate_business_verification(_check(business_status="suspended"))
    assert decision.outcome is VerificationOutcome.REJECT_CLOSED


def test_unverified_none_blocks():
    # 검증 응답 없음(degrade) → 자동통과 금지.
    assert evaluate_business_verification(None).outcome is VerificationOutcome.BLOCK_UNVERIFIED


def test_valid_none_blocks():
    # 진위 미확인(status 조회만) → BLOCK, 자동통과 금지.
    decision = evaluate_business_verification(
        _check(valid=None, representative_match=None, start_date_match=None)
    )
    assert decision.outcome is VerificationOutcome.BLOCK_UNVERIFIED


def test_unknown_status_blocks():
    decision = evaluate_business_verification(_check(valid=True, business_status="unknown"))
    assert decision.outcome is VerificationOutcome.BLOCK_UNVERIFIED
