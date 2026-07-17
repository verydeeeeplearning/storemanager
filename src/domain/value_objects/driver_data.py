"""드라이버 경계 DTO — 순수 도메인 (PLAN_02 §1.1, 외부 무의존).

외부 응답을 정규화한 결과(`RegionData`·`WeatherData`·`GrantCatalog`·`LawText`)와 드라이버
호출 결과/관측(`DriverResult`·`DriverObservation`)·알림 전달 결과(`DeliveryResult`)가
application/infra 경계를 넘는다. 모두 frozen, stdlib만 사용.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal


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
class RegionData:
    """소진공 상가업소 정규화 — 업종 대/중/소 + 좌표 (SEMAS 15012005)."""

    store_name: str
    industry_large: str
    industry_medium: str
    industry_small: str
    longitude: float | None
    latitude: float | None
    region_code: str | None = None


@dataclass(frozen=True)
class WeatherData:
    """기상청 단기예보 정규화 (KMA 15084084)."""

    base_date: str
    base_time: str
    nx: int
    ny: int
    temperature_c: float | None = None
    precipitation_prob_pct: int | None = None
    sky: str | None = None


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


VisionStatus = Literal["pass", "fail", "invalid"]


@dataclass(frozen=True)
class VisionJudgment:
    """Vision 판정 결과 DTO — driver↔application 경계 (PLAN_02 Phase 2 · PLAN_03 Phase 3)."""

    status: VisionStatus
    confidence: float
    model_name: str
    prompt_version: str
    token_cost_krw: int
    trace_id: str
    reason: str | None = None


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

    status: Literal["delivered", "queued", "skipped_opt_out", "failed", "rejected_channel"]
    channel: str
    target_id: str
    detail: str | None = None
