"""MON-03 지원금 도메인 — 공고·테넌트프로필·신청서 상태(초안) (PLAN_04 Phase 1 · SPEC §9.4).

외부 무의존(Clean Arch). 매칭은 결정적 룰(`grant_match`)로 판정한다.

T3 구조적 차단: 신청서 상태(`ApplicationStatus`)에는 `submitted`/`qualified`/`confirmed`가
**의도적으로 부재**한다. 자동 제출·자격 확정 경로를 도메인에 두지 않는다(SPEC §9.4 MUST).
초안(L1)까지만 모델링하고, 실제 제출은 사람이 외부에서 수행한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

ELIGIBILITY_AXES: tuple[str, ...] = ("biz_type", "region", "annual_revenue_krw", "employee_count")
"""적격 판정이 보는 네 축. 순서는 판정 규칙 목록의 순서와 같다."""


class RequirementOutcome(StrEnum):
    """점주가 공고 원문을 읽고 고른 결과 (P71-F030 후보 3).

    세 값뿐이다. '판단할 수 없다' 는 값을 만들지 않는다 - 기록이 없는 상태가 곧 판단 불가이고,
    그 상태는 판정이 `unknown`(확인 필요)으로 보여 준다.

    - `met`: 공고에 요건이 있고, 이 매장이 충족한다.
    - `not_met`: 공고에 요건이 있고, 이 매장이 충족하지 못한다.
    - `not_applicable`: 공고 원문에 해당 요건 제한이 없다.
    """

    MET = "met"
    NOT_MET = "not_met"
    NOT_APPLICABLE = "not_applicable"


@dataclass(frozen=True)
class RequirementConfirmation:
    """점주의 '요건 확인' 한 건이 판정에 주는 정보.

    `covered_axes` 는 확인 당시 공고에서 읽지 못했던 축이다. 판정은 공고에서 이미 읽은 축을
    이 확인으로 바꾸지 않는다.
    """

    outcome: RequirementOutcome
    covered_axes: frozenset[str]

    def __post_init__(self) -> None:
        if not self.covered_axes:
            raise ValueError("a requirement confirmation must cover at least one axis")
        unknown = self.covered_axes - set(ELIGIBILITY_AXES)
        if unknown:
            raise ValueError(f"unknown eligibility axes: {sorted(unknown)}")


@dataclass(frozen=True)
class TenantProfile:
    """매칭 입력 — 테넌트 업종·지역·연매출·직원수(적격 판정용).

    `employee_count=None`은 '직원수 미입력'(fail-closed 신호)을 뜻한다. 직원수 요건이 걸린
    고용지원금 공고에 대해 미입력은 오탐 방지를 위해 배제한다(`grant_match.is_eligible`).
    """

    tenant_id: str
    biz_type: str
    region: str
    annual_revenue_krw: int
    employee_count: int | None = None


@dataclass(frozen=True)
class Grant:
    """매칭에 필요한 지원금 공고 도메인 뷰(catalog에서 투영).

    빈 `eligible_biz_types`/`eligible_regions`는 '전업종/전국'(제한 없음),
    `max_revenue_krw=None`은 '매출 무관'을 뜻한다.
    `min_employee_count`/`max_employee_count`는 상시근로자 수 요건 구간이며 둘 다 None이면
    '직원수 제한 없음'(전업종 관례와 정합)이다.

    🔴 **빈 값은 두 가지를 뜻할 수 있다** - '제한 없음'과 '공고에서 읽지 못함'(P71-F030).
    값만으로는 구별되지 않으므로 `extracted_axes` 가 구별한다. 공고에서 요건을 **읽은** 축의
    이름(`ELIGIBILITY_AXES` 의 부분집합)을 담는다. 값이 적혀 있는 축은 이 집합과 무관하게
    '읽은 것'이고, 값이 비어 있는 축은 이 집합에 들어 있을 때만 '제한 없음'이다.
    `explain_eligibility` 는 읽지 못한 축을 `unknown` 으로 판정한다.

    `None` 은 **호출자가 요건을 완전하게 구성했다**는 뜻이다(단위 시험의 직접 구성,
    `is_eligible` 만 쓰는 초안 경로). 카탈로그 행에서 만드는 투영은 이 값을 항상 명시한다 -
    읽었다는 표시가 없는 행이 '모두 읽음'으로 해석되면 이 결함이 되살아난다.
    """

    external_id: str
    title: str
    eligible_biz_types: tuple[str, ...]
    eligible_regions: tuple[str, ...]
    max_revenue_krw: int | None
    apply_end: str | None  # "YYYYMMDD" 또는 "YYYY-MM-DD" — 해석은 `parse_apply_end`
    source_url: str
    confidence: float
    min_employee_count: int | None = None
    max_employee_count: int | None = None
    extracted_axes: frozenset[str] | None = None


class ApplicationStatus(StrEnum):
    """신청서 상태 (L1 초안까지만).

    NOTE(T3): `submitted`/`qualified`/`confirmed`는 의도적으로 부재 — 자동 제출·자격 확정
    경로를 코드에 두지 않는다(SPEC §9.4). 제출은 사람이 외부에서 수행한다.
    """

    DRAFT = "draft"
    EXPIRED = "expired"
