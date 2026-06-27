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
