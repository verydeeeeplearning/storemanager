"""Phase 2 GRO/INT 순수 도메인 모델과 결정적 계산 (PLAN_12~17)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import ceil
from typing import Literal

from src.domain.entities.phase2_foundations import _aware, _credential_ref, _payload_ref
from src.domain.errors import InvalidValue, SubagentPolicyError

ReviewPlatform = Literal["google", "naver", "kakao", "baemin"]
DemandSource = Literal["pos", "user_input"]
ForecastSource = Literal["pos", "user_input", "disabled"]


def _required(value: str, name: str) -> None:
    if not value.strip():
        raise InvalidValue(f"{name} 필수")


def _nonnegative(value: int | float, name: str) -> None:
    if value < 0:
        raise InvalidValue(f"{name}는 0 이상")


@dataclass(frozen=True)
class BrandVoice:
    tenant_id: str
    tone: str
    signature: str

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        _required(self.tone, "tone")
        _required(self.signature, "signature")


@dataclass(frozen=True)
class Review:
    tenant_id: str
    store_id: str
    review_id: str
    platform: ReviewPlatform
    rating: int
    text: str

    def __post_init__(self) -> None:
        for value, name in (
            (self.tenant_id, "tenant_id"),
            (self.store_id, "store_id"),
            (self.review_id, "review_id"),
            (self.text, "text"),
        ):
            _required(value, name)
        if self.platform not in {"google", "naver", "kakao", "baemin"}:
            raise InvalidValue(f"지원하지 않는 review platform: {self.platform}")
        if not 1 <= self.rating <= 5:
            raise InvalidValue("rating은 1~5")


@dataclass(frozen=True)
class ReviewReply:
    tenant_id: str
    review_id: str
    platform: ReviewPlatform
    draft: str

    def __post_init__(self) -> None:
        for value, name in (
            (self.tenant_id, "tenant_id"),
            (self.review_id, "review_id"),
            (self.draft, "draft"),
        ):
            _required(value, name)
        if self.platform not in {"google", "naver", "kakao", "baemin"}:
            raise InvalidValue(f"지원하지 않는 review platform: {self.platform}")


def render_review_reply(review: Review, voice: BrandVoice) -> ReviewReply:
    if review.rating >= 4:
        body = "소중한 리뷰에 감사드립니다. 다음 방문도 만족스럽게 준비하겠습니다."
    elif review.rating == 3:
        body = "의견 감사합니다. 말씀해 주신 부분을 살펴 더 나아지겠습니다."
    else:
        body = "이용에 불편을 드려 죄송합니다. 확인하고 개선하겠습니다."
    return ReviewReply(
        review.tenant_id,
        review.review_id,
        review.platform,
        f"{voice.tone} {body} {voice.signature}",
    )


# ─────────────────────────────────────────────────────────────────────────────
# 외부 리뷰 플랫폼 인입 (PLAN_60 P6.3 · A13)
#
# 🔒 **POS 웹훅과 같은 모양을 쓴다.** 이 레포에는 서명된 인입 계약이 이미 하나 있고
#    (`PosConnection`·`PosWebhookEvent`), 그것이 정한 규칙 — 시크릿은 `cred://` 참조,
#    스코프는 연결 행에서 파생, 이벤트는 멱등 — 은 리뷰에도 그대로 옳다. 두 번째 모양을
#    만들면 다음 사람이 어느 쪽이 정본인지 물어야 한다([[sync-list-cannot-count-itself]]).
#
# ⚠️ **플랫폼별 현실은 다르다.** 공식 답글 API 는 구글만 있고 네이버·카카오맵·배민은
#    없다(`데이터소스_리서치` §3). 그래서 이 인입은 *답글을 보내는 길*이 아니라
#    **리뷰를 받아 오는 길**이며, 게시는 사람이 한다.
# ─────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ReviewConnection:
    """한 매장 × 한 플랫폼의 인입 연결. **스코프의 정본이 여기다.**

    🔒 `store_id` 를 웹훅 **본문에서 읽지 않는다.** 본문은 외부가 쓰는 값이므로, 그것으로
    매장을 정하면 서명만 맞으면 남의 매장에 리뷰를 심을 수 있다. URL 이 연결을 가리키고
    연결이 매장을 말한다 — 도구 스키마에 `store_id` 를 넣지 않는 것과 같은 규칙이다.
    """

    tenant_id: str
    store_id: str
    platform: ReviewPlatform
    webhook_secret_ref: str
    consent_granted: bool

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        _required(self.store_id, "store_id")
        if self.platform not in {"google", "naver", "kakao", "baemin"}:
            raise InvalidValue(f"지원하지 않는 review platform: {self.platform}")
        _credential_ref(self.webhook_secret_ref)


@dataclass(frozen=True)
class ReviewWebhookEvent:
    """한 번의 인입. `event_id` 가 멱등 키이고 `raw_payload_ref` 는 **참조**다.

    🔒 원문 본문은 State Plane 에 남기지 않는다 — POS 인입이 세운 규칙 그대로다.
    """

    tenant_id: str
    store_id: str
    platform: ReviewPlatform
    event_id: str
    occurred_at: datetime
    signature: str
    raw_payload_ref: str

    def __post_init__(self) -> None:
        for name in ("tenant_id", "store_id", "event_id", "signature"):
            _required(getattr(self, name), name)
        if self.platform not in {"google", "naver", "kakao", "baemin"}:
            raise InvalidValue(f"지원하지 않는 review platform: {self.platform}")
        _aware(self.occurred_at, "occurred_at")
        _payload_ref(self.raw_payload_ref, "raw_payload_ref")


@dataclass(frozen=True)
class ReviewBatch:
    """한 이벤트가 만든 리뷰들. 영속·중복판정의 단위."""

    tenant_id: str
    store_id: str
    platform: ReviewPlatform
    event_id: str
    raw_payload_ref: str
    reviews: tuple[Review, ...]

    def __post_init__(self) -> None:
        for name in ("tenant_id", "store_id", "event_id"):
            _required(getattr(self, name), name)
        _payload_ref(self.raw_payload_ref, "raw_payload_ref")


@dataclass(frozen=True)
class SnsDraft:
    tenant_id: str
    caption: str
    hashtags: tuple[str, ...]
    suggested_hour: int

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        _required(self.caption, "caption")
        if not 0 <= self.suggested_hour <= 23:
            raise InvalidValue("suggested_hour는 0~23")


def render_sns_draft(
    voice: BrandVoice,
    subject: str,
    hashtags: tuple[str, ...],
    suggested_hour: int,
) -> SnsDraft:
    _required(subject, "subject")
    normalized = tuple(
        f"#{tag.lstrip('#').replace(' ', '')}" for tag in hashtags if tag.lstrip("#").strip()
    )
    return SnsDraft(
        voice.tenant_id,
        f"{voice.tone} {subject} 소식을 전합니다. {voice.signature}",
        normalized,
        suggested_hour,
    )


@dataclass(frozen=True)
class InstagramSchedule:
    tenant_id: str
    draft: SnsDraft
    account_id: str
    scheduled_at: datetime
    consent_ref: str
    idempotency_key: str

    def __post_init__(self) -> None:
        for value, name in (
            (self.tenant_id, "tenant_id"),
            (self.account_id, "account_id"),
            (self.consent_ref, "consent_ref"),
            (self.idempotency_key, "idempotency_key"),
        ):
            _required(value, name)
        if self.draft.tenant_id != self.tenant_id:
            raise InvalidValue("InstagramSchedule draft tenant 불일치")
        if self.scheduled_at.tzinfo is None or self.scheduled_at.utcoffset() is None:
            raise InvalidValue("scheduled_at은 timezone-aware datetime")


@dataclass(frozen=True)
class Customer:
    tenant_id: str
    customer_id: str
    visits: int
    consent_ref: str = ""
    opted_out: bool = False
    sends_in_period: int = 0

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        _required(self.customer_id, "customer_id")
        _nonnegative(self.visits, "visits")
        _nonnegative(self.sends_in_period, "sends_in_period")


@dataclass(frozen=True)
class CustomerSegment:
    tenant_id: str
    customer_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        if any(not customer_id for customer_id in self.customer_ids):
            raise InvalidValue("customer_id 필수")
        if len(self.customer_ids) != len(set(self.customer_ids)):
            raise InvalidValue("segment customer_id 중복 금지")


def consented_segment(
    tenant_id: str,
    customers: tuple[Customer, ...],
    *,
    min_visits: int,
    frequency_cap: int,
) -> CustomerSegment:
    _nonnegative(min_visits, "min_visits")
    if frequency_cap <= 0:
        raise InvalidValue("frequency_cap은 1 이상")
    ids = sorted(
        {
            customer.customer_id
            for customer in customers
            if customer.consent_ref
            and not customer.opted_out
            and customer.visits >= min_visits
            and customer.sends_in_period < frequency_cap
        }
    )
    return CustomerSegment(tenant_id, tuple(ids))


@dataclass(frozen=True)
class Campaign:
    tenant_id: str
    campaign_id: str
    template_id: str
    message: str
    frequency_cap: int
    template_approved: bool = False

    def __post_init__(self) -> None:
        for value, name in (
            (self.tenant_id, "tenant_id"),
            (self.campaign_id, "campaign_id"),
            (self.template_id, "template_id"),
            (self.message, "message"),
        ):
            _required(value, name)
        if self.frequency_cap <= 0:
            raise InvalidValue("frequency_cap은 1 이상")


@dataclass(frozen=True)
class CampaignDispatch:
    tenant_id: str
    delivered_customer_ids: tuple[str, ...]
    delivery_refs: tuple[str, ...]


@dataclass(frozen=True)
class StoreKpi:
    tenant_id: str
    store_id: str
    fulfillment_rate: float
    sales_krw: int
    claims: int

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        _required(self.store_id, "store_id")
        if not 0 <= self.fulfillment_rate <= 1:
            raise InvalidValue("fulfillment_rate는 0~1")
        _nonnegative(self.sales_krw, "sales_krw")
        _nonnegative(self.claims, "claims")


@dataclass(frozen=True)
class HeatmapCell:
    tenant_id: str
    store_id: str
    health_score: float
    fulfillment_rate: float
    sales_krw: int
    claims: int


@dataclass(frozen=True)
class MonitorSnapshot:
    tenant_id: str
    cells: tuple[HeatmapCell, ...]
    total_sales_krw: int


def make_monitor_snapshot(tenant_id: str, kpis: tuple[StoreKpi, ...]) -> MonitorSnapshot:
    cells = tuple(
        HeatmapCell(
            tenant_id,
            kpi.store_id,
            round(max(0.0, kpi.fulfillment_rate - kpi.claims * 0.05), 4),
            kpi.fulfillment_rate,
            kpi.sales_krw,
            kpi.claims,
        )
        for kpi in sorted(kpis, key=lambda item: item.store_id)
    )
    return MonitorSnapshot(tenant_id, cells, sum(kpi.sales_krw for kpi in kpis))


@dataclass(frozen=True)
class WeatherForecast:
    tenant_id: str
    store_id: str
    precipitation_prob_pct: int
    temperature_c: float

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        _required(self.store_id, "store_id")
        if not 0 <= self.precipitation_prob_pct <= 100:
            raise InvalidValue("precipitation_prob_pct는 0~100")


@dataclass(frozen=True)
class SeasonEvent:
    tenant_id: str
    name: str
    days_until: int

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        _required(self.name, "name")
        _nonnegative(self.days_until, "days_until")


@dataclass(frozen=True)
class MonitorAlert:
    tenant_id: str
    kind: Literal["weather", "season"]
    message: str
    store_id: str | None = None
    autonomy_level: Literal["L0"] = "L0"


def make_monitor_alerts(
    tenant_id: str,
    weather: tuple[WeatherForecast, ...],
    seasons: tuple[SeasonEvent, ...],
    *,
    season_lead_days: int,
) -> tuple[MonitorAlert, ...]:
    _nonnegative(season_lead_days, "season_lead_days")
    alerts = [
        MonitorAlert(
            tenant_id,
            "weather",
            f"강수확률 {item.precipitation_prob_pct}% — 운영 계획을 확인하세요.",
            item.store_id,
        )
        for item in weather
        if item.precipitation_prob_pct >= 60
    ]
    alerts.extend(
        MonitorAlert(
            tenant_id,
            "season",
            f"{event.name}까지 {event.days_until}일 — 시즌 준비를 확인하세요.",
        )
        for event in seasons
        if event.days_until <= season_lead_days
    )
    return tuple(alerts)


@dataclass(frozen=True)
class DemandSample:
    tenant_id: str
    slot: str
    units: int
    quality_score: float
    source: DemandSource

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        _required(self.slot, "slot")
        _nonnegative(self.units, "units")
        if not 0 <= self.quality_score <= 1:
            raise InvalidValue("quality_score는 0~1")
        if self.source not in {"pos", "user_input"}:
            raise InvalidValue(f"지원하지 않는 demand source: {self.source}")


@dataclass(frozen=True)
class DemandForecast:
    tenant_id: str
    active: bool
    source: ForecastSource
    peak_units: int
    expected_units: int
    staffing_headcount: int
    order_units: int
    seasonal_units: int
    confidence: float
    degraded: bool
    reason: str = ""


def calculate_demand_forecast(
    tenant_id: str,
    pos_samples: tuple[DemandSample, ...],
    user_samples: tuple[DemandSample, ...],
    *,
    quality_threshold: float,
    units_per_staff: int,
    order_days: int,
    season_multiplier: float,
) -> DemandForecast:
    if not 0 <= quality_threshold <= 1:
        raise InvalidValue("quality_threshold는 0~1")
    if units_per_staff <= 0 or order_days <= 0 or season_multiplier <= 0:
        raise InvalidValue("forecast 계수는 양수")
    pos_quality = (
        sum(sample.quality_score for sample in pos_samples) / len(pos_samples)
        if pos_samples
        else 0.0
    )
    samples: tuple[DemandSample, ...]
    source: ForecastSource
    if pos_samples and pos_quality >= quality_threshold:
        samples, source, degraded, confidence = pos_samples, "pos", False, pos_quality
    elif user_samples:
        samples, source, degraded, confidence = user_samples, "user_input", True, 0.5
    else:
        return DemandForecast(
            tenant_id,
            False,
            "disabled",
            0,
            0,
            0,
            0,
            0,
            pos_quality,
            True,
            "POS quality below threshold and USER-INPUT fallback missing",
        )
    peak = max(sample.units for sample in samples)
    expected = ceil(sum(sample.units for sample in samples) / len(samples))
    return DemandForecast(
        tenant_id=tenant_id,
        active=True,
        source=source,
        peak_units=peak,
        expected_units=expected,
        staffing_headcount=ceil(peak / units_per_staff),
        order_units=ceil(expected * order_days),
        seasonal_units=ceil(expected * season_multiplier),
        confidence=round(confidence, 4),
        degraded=degraded,
    )


@dataclass(frozen=True)
class LocationFact:
    tenant_id: str
    address: str
    competitor_count: int
    footfall_per_day: int
    households: int
    avg_rent_krw: int
    source: str

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        _required(self.address, "address")
        _required(self.source, "source")
        for value, name in (
            (self.competitor_count, "competitor_count"),
            (self.footfall_per_day, "footfall_per_day"),
            (self.households, "households"),
            (self.avg_rent_krw, "avg_rent_krw"),
        ):
            _nonnegative(value, name)


@dataclass(frozen=True)
class LocationBrief:
    tenant_id: str
    address: str
    competitor_count: int
    footfall_per_day: int
    households: int
    avg_rent_krw: int
    source_count: int
    limitation: str

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        _required(self.address, "address")
        for value, name in (
            (self.competitor_count, "competitor_count"),
            (self.footfall_per_day, "footfall_per_day"),
            (self.households, "households"),
            (self.avg_rent_krw, "avg_rent_krw"),
            (self.source_count, "source_count"),
        ):
            _nonnegative(value, name)


def make_location_brief(tenant_id: str, facts: tuple[LocationFact, ...]) -> LocationBrief:
    if not facts:
        raise InvalidValue("location facts 필수")
    addresses = {fact.address for fact in facts}
    if len(addresses) != 1:
        raise InvalidValue("서로 다른 주소 fact 혼합 금지")
    return LocationBrief(
        tenant_id=tenant_id,
        address=facts[0].address,
        competitor_count=sum(fact.competitor_count for fact in facts),
        footfall_per_day=sum(fact.footfall_per_day for fact in facts),
        households=sum(fact.households for fact in facts),
        avg_rent_krw=ceil(sum(fact.avg_rent_krw for fact in facts) / len(facts)),
        source_count=len({fact.source for fact in facts}),
        limitation="유동인구·전환율은 추정치이며 현장 검증이 필요합니다.",
    )


@dataclass(frozen=True)
class LocationScenario:
    tenant_id: str
    address: str
    monthly_sales_krw: int
    monthly_rent_krw: int
    operating_margin_krw: int
    assumptions: tuple[str, ...]


def make_location_scenario(
    brief: LocationBrief,
    *,
    conversion_rate: float,
    average_ticket_krw: int,
    open_days: int,
    variable_cost_rate: float,
) -> LocationScenario:
    if not 0 <= conversion_rate <= 1 or not 0 <= variable_cost_rate <= 1:
        raise InvalidValue("rate는 0~1")
    if average_ticket_krw <= 0 or open_days <= 0:
        raise InvalidValue("ticket/open_days는 양수")
    sales = int(brief.footfall_per_day * conversion_rate * average_ticket_krw * open_days)
    margin = int(sales * (1 - variable_cost_rate)) - brief.avg_rent_krw
    return LocationScenario(
        brief.tenant_id,
        brief.address,
        sales,
        brief.avg_rent_krw,
        margin,
        (
            f"conversion_rate={conversion_rate}",
            f"average_ticket_krw={average_ticket_krw}",
            f"open_days={open_days}",
            f"variable_cost_rate={variable_cost_rate}",
        ),
    )


_RESEARCH_TOOLS = frozenset({"region_api_fetch", "molit_fetch", "okf_view"})


@dataclass(frozen=True)
class ResearchSubagentContract:
    tenant_id: str
    address: str
    allowed_tools: tuple[str, ...]
    max_action_risk_tier: Literal["R0", "R1"] = "R1"
    read_only: bool = True

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        _required(self.address, "address")
        if not self.read_only or self.max_action_risk_tier not in {"R0", "R1"}:
            raise SubagentPolicyError("research subagent는 read-only R1 이하")
        unknown = set(self.allowed_tools) - _RESEARCH_TOOLS
        if unknown:
            raise SubagentPolicyError(f"research write/unknown tool 금지: {sorted(unknown)}")
        if not self.allowed_tools:
            raise SubagentPolicyError("research allowed_tools 필수")
