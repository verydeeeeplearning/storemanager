"""사업자등록 진위/상태 fail-closed 검증 — 순수 도메인 결정 (§9-11, 외부 무의존).

국세청 진위(BusinessRegistrationCheck)를 온보딩 게이트 결정(VerificationDecision)으로 환원한다.
핵심 원칙: **미검증·판정불가는 자동 통과 금지**(BLOCK_UNVERIFIED). 실값(진위 응답)은 국세청
serviceKey 발급·라이브 확정 후 적재되며(human gate), 부재 시 이 서비스가 BLOCK으로 막는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from src.domain.value_objects.driver_data import BusinessRegistrationCheck


class VerificationOutcome(StrEnum):
    """온보딩 사업자 검증 게이트 결과."""

    PASS = "pass"  # 진위 일치 + 계속사업자
    REJECT = "reject"  # 진위 불일치(대표자/개업일/상호)
    REJECT_CLOSED = "reject_closed"  # 폐업/휴업 상태
    BLOCK_UNVERIFIED = "block_unverified"  # 미검증·판정불가(fail-closed, 자동통과 금지)


@dataclass(frozen=True)
class VerificationDecision:
    """검증 결정 + 사유. presentation/use case가 온보딩 진행·차단을 판정하는 근거."""

    outcome: VerificationOutcome
    reason: str


def evaluate_business_verification(
    check: BusinessRegistrationCheck | None,
) -> VerificationDecision:
    """진위/상태 → 게이트 결정. degrade·미확인은 BLOCK(fail-closed, 자동통과 금지).

    우선순위: 판정불가(None/valid None) → 폐업·휴업 → 진위 불일치 → 계속+진위 일치 통과.
    """
    if check is None:
        return VerificationDecision(
            VerificationOutcome.BLOCK_UNVERIFIED, "검증 응답 없음(degrade/미조회)"
        )
    # 상태 우선 — 폐업/휴업은 진위와 무관하게 차단.
    if check.business_status == "closed":
        return VerificationDecision(VerificationOutcome.REJECT_CLOSED, "폐업 사업자")
    if check.business_status == "suspended":
        return VerificationDecision(VerificationOutcome.REJECT_CLOSED, "휴업 사업자")
    # 진위 미확인(status 조회만·판정불가) → 자동통과 금지.
    if check.valid is None or check.business_status == "unknown":
        return VerificationDecision(
            VerificationOutcome.BLOCK_UNVERIFIED, "진위/상태 판정불가 — 수동확인 필요"
        )
    if check.valid is False:
        return VerificationDecision(VerificationOutcome.REJECT, "사업자등록 진위 불일치")
    # 개별 항목 불일치(대표자/개업일)도 거부.
    if check.representative_match is False or check.start_date_match is False:
        return VerificationDecision(VerificationOutcome.REJECT, "대표자/개업일 불일치")
    if check.valid is True and check.business_status == "active":
        return VerificationDecision(VerificationOutcome.PASS, "진위 일치 + 계속사업자")
    # fail-closed 기본값 — 위 분기에 안 걸리면 통과시키지 않는다.
    return VerificationDecision(
        VerificationOutcome.BLOCK_UNVERIFIED, "판정 조건 미충족 — 수동확인 필요"
    )
