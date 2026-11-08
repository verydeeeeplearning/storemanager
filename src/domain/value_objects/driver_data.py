"""드라이버 경계 DTO — 순수 도메인 (PLAN_02 §1.1, 외부 무의존).

외부 응답을 정규화한 결과(`GrantCatalog`·`LawText`)와 드라이버
호출 결과/관측(`DriverResult`·`DriverObservation`)·알림 전달 결과(`DeliveryResult`)가
application/infra 경계를 넘는다. 모두 frozen, stdlib만 사용.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from src.domain.errors import InvalidValue
from src.domain.value_objects.delivery_stage import DeliveryEvidence

ELIGIBILITY_AXES: tuple[str, ...] = ("biz_type", "region", "annual_revenue_krw", "employee_count")
"""적격 판정이 보는 네 축. 순서는 판정 규칙 목록의 순서와 같다."""


@dataclass(frozen=True)
class DriverObservation:
    """driver/model span 관측 — trace 연계 + retry/degraded/raw·normalized ref (PLAN_02 §3)."""

    status: Literal["ok", "degraded", "error"]
    attempts: int
    from_cache: bool
    degraded: bool
    raw_ref: str | None
    normalized_ref: str | None
    latency_ms: int
    per_tool_timeout_ms: int
    trace_id: str
    span_id: str
    backoffs_ms: tuple[int, ...] = ()


@dataclass(frozen=True)
class DriverResult:
    """드라이버 호출 결과 — 정규화 산출물 + 캐시/degrade 상태 + 관측."""

    success: bool
    normalized: Any
    raw_ref: str | None
    from_cache: bool
    degraded: bool
    attempts: int
    observation: DriverObservation


@dataclass(frozen=True)
class GrantRequirements:
    """공고 원문에서 **읽은** 자격 요건 (P71-F030).

    `extracted_axes` 는 요건을 실제로 읽은 축이다. 값이 비어 있는 축은 그 축이 여기 들어 있을 때만
    '제한 없음'이다. 읽지 못한 축은 값을 비워 두고 목록에도 넣지 않는다 - 그러면 적격 판정이
    그 축을 `unknown` 으로 남긴다. 없는 정보를 지어내는 것보다 비워 두는 쪽이 정직하다.
    """

    extracted_axes: tuple[str, ...] = ()
    biz_type: str | None = None
    region: str | None = None
    max_revenue_krw: int | None = None
    min_employee_count: int | None = None
    max_employee_count: int | None = None

    def __post_init__(self) -> None:
        if len(set(self.extracted_axes)) != len(self.extracted_axes):
            raise InvalidValue("extracted_axes must be unique")
        unknown = [axis for axis in self.extracted_axes if axis not in ELIGIBILITY_AXES]
        if unknown:
            raise InvalidValue(f"unknown eligibility axes: {unknown}")
        for axis, present in (
            ("biz_type", self.biz_type is not None),
            ("region", self.region is not None),
            ("annual_revenue_krw", self.max_revenue_krw is not None),
            (
                "employee_count",
                self.min_employee_count is not None or self.max_employee_count is not None,
            ),
        ):
            if present and axis not in self.extracted_axes:
                raise InvalidValue(f"{axis} has a value but was not declared as read")
        for count in (self.max_revenue_krw, self.min_employee_count, self.max_employee_count):
            if count is not None and (isinstance(count, bool) or count < 0):
                raise InvalidValue("requirement counts must not be negative")
        if (
            self.min_employee_count is not None
            and self.max_employee_count is not None
            and self.min_employee_count > self.max_employee_count
        ):
            raise InvalidValue("min_employee_count must not exceed max_employee_count")


@dataclass(frozen=True)
class GrantCatalog:
    """지원사업 공고 정규화(기업마당/ K-Startup). 전역 카탈로그는 tenant_id=None (SPEC §13)."""

    external_id: str
    title: str
    field: str
    apply_start: str | None
    apply_end: str | None
    supervising_inst: str | None
    operating_inst: str | None
    receiving_inst: str | None
    registered_at: str | None
    detail_url: str | None
    source_url: str
    tenant_id: str | None = None
    # 공고 원문에서 읽은 자격 요건. 현재 드라이버는 읽지 않으므로 None 이고, 그러면 수집 행은
    # 모든 축을 '읽지 못함'으로 적재된다.
    requirements: GrantRequirements | None = None


@dataclass(frozen=True)
class SalesLine:
    """POS 메뉴별 판매 1건 — SalesSnapshot.lines 원소 (per-menu 소스만, aggregate는 미포함)."""

    menu_id: str
    units_sold: int
    amount_krw: int
    source_row_id: str | None = None
    business_date: str | None = None


@dataclass(frozen=True)
class SalesSnapshot:
    """POS/카드사 매출 정규화 — [Phase2 실POS] driver↔application 경계 (§5.3 · PLAN_02).

    per-menu 소스(토스플레이스)는 `lines`에 메뉴 라인을 담고, aggregate 소스(쿠콘 CODEF 카드
    승인 총액)는 `lines=()` 빈 tuple + total_sales_krw만 채운다. raw/normalized 분리(raw_ref는
    원본 캐시 참조). tenant 스코프 필수(전역 아님) — 매장 매출은 개별 테넌트 소유.
    """

    tenant_id: str
    source: Literal["tossplace", "pos_partner", "codef"]
    period_start: str
    period_end: str
    total_sales_krw: int
    lines: tuple[SalesLine, ...] = ()
    currency: str = "KRW"
    captured_at: str = ""
    raw_ref: str | None = None
    source_url: str = ""
    store_id: str | None = None


@dataclass(frozen=True)
class BusinessRegistrationCheck:
    """국세청 사업자등록 진위/상태 정규화 — [Phase2 실POS] fail-closed 검증 입력 (§9-11).

    `valid`: 진위(대표자·개업일·상호 일치) — status 조회만이면 None(진위 미확인). `business_status`:
    사업 상태(계속=active/휴업=suspended/폐업=closed/미상=unknown). representative_match·
    start_date_match는 진위(validate) 조회 시 개별 일치 여부. 전역 아님(테넌트 소유).
    """

    b_no: str
    valid: bool | None
    business_status: Literal["active", "suspended", "closed", "unknown"]
    representative_match: bool | None = None
    start_date_match: bool | None = None
    source_url: str = ""
    tenant_id: str | None = None


@dataclass(frozen=True)
class LawText:
    """법제처 조문 — OKF RuleReference 근거 전용(계산 미사용, SPEC §6.3)."""

    law_id: str
    article_no: str
    title: str
    body: str
    source_url: str
    promulgation_date: str | None = None
    # 조문키(법제처 고유) — 가지조문·편장절 row가 조문번호를 공유해도 유일. concept_id 충돌 방지.
    article_key: str = ""


@dataclass(frozen=True)
class StoredFile:
    """업로드 저장 산출 — tenant prefix·sha256·서버 captured_at (진단 §D-3, append-only)."""

    key: str
    tenant_id: str
    sha256: str
    size: int
    content_type: str
    captured_at: str
    signed_url: str | None = None


@dataclass(frozen=True)
class DeliveryResult:
    """알림 전달 결과 (NotifyPort.send 반환)."""

    status: Literal[
        "delivered",
        "queued",
        "skipped_opt_out",
        "failed",
        "rejected_channel",
        "unknown",
        "skipped_frequency",
    ]
    channel: str
    target_id: str
    detail: str | None = None
    receipt_ref: str | None = None
    evidence: DeliveryEvidence | None = None
    retry_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.receipt_ref is not None and (
            not isinstance(self.receipt_ref, str)
            or not self.receipt_ref.strip()
            or len(self.receipt_ref) > 500
            or not self.receipt_ref.isprintable()
        ):
            raise InvalidValue("delivery receipt reference must be bounded and printable")
        if self.evidence is not None and not isinstance(self.evidence, DeliveryEvidence):
            raise InvalidValue("delivery evidence must use the canonical evidence contract")
        if self.retry_at is not None and (
            self.retry_at.tzinfo is None or self.retry_at.utcoffset() is None
        ):
            raise InvalidValue("notification retry time must be timezone-aware")
