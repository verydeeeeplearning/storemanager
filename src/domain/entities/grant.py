"""MON-03 지원금 도메인 — 공고·테넌트프로필·신청서(초안) (PLAN_04 Phase 1 · SPEC §9.4).

외부 무의존(Clean Arch). 매칭은 결정적 룰(`grant_match`)로 판정한다.

T3 구조적 차단: `GrantApplication`의 상태에는 `submitted`/`qualified`/`confirmed`가
**의도적으로 부재**한다. 자동 제출·자격 확정 경로를 도메인에 두지 않는다(SPEC §9.4 MUST).
초안(L1)까지만 모델링하고, 실제 제출은 사람이 외부에서 수행한다.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


@dataclass(frozen=True)
class TenantProfile:
    """매칭 입력 — 테넌트 업종·지역·연매출(적격 판정용)."""

    tenant_id: str
    biz_type: str
    region: str
    annual_revenue_krw: int


@dataclass(frozen=True)
class Grant:
    """매칭에 필요한 지원금 공고 도메인 뷰(catalog에서 투영).

    빈 `eligible_biz_types`/`eligible_regions`는 '전업종/전국'(제한 없음),
    `max_revenue_krw=None`은 '매출 무관'을 뜻한다.
    """

    external_id: str
    title: str
    eligible_biz_types: tuple[str, ...]
    eligible_regions: tuple[str, ...]
    max_revenue_krw: int | None
    apply_end: str | None  # "YYYYMMDD"
    source_url: str
    confidence: float


class ApplicationStatus(StrEnum):
    """신청서 상태 (L1 초안까지만).

    NOTE(T3): `submitted`/`qualified`/`confirmed`는 의도적으로 부재 — 자동 제출·자격 확정
    경로를 코드에 두지 않는다(SPEC §9.4). 제출은 사람이 외부에서 수행한다.
    """

    DRAFT = "draft"
    EXPIRED = "expired"


@dataclass(frozen=True)
class GrantApplication:
    """지원금 신청서 초안 — 테넌트 소유(grant_applications, RLS tenant)."""

    grant_id: str
    tenant_id: str
    store_id: str
    draft_ref: str
    confidence: float
    status: ApplicationStatus = ApplicationStatus.DRAFT
