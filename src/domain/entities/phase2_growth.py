"""Phase 2 GRO/INT 순수 도메인 모델과 결정적 계산 (PLAN_12~17)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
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
class DemandSample:
    tenant_id: str
    slot: str
    units: int
    quality_score: float
    source: DemandSource
    observed_on: date | None = None

    def __post_init__(self) -> None:
        _required(self.tenant_id, "tenant_id")
        _required(self.slot, "slot")
        _nonnegative(self.units, "units")
        if not 0 <= self.quality_score <= 1:
            raise InvalidValue("quality_score는 0~1")
        if self.source not in {"pos", "user_input"}:
            raise InvalidValue(f"지원하지 않는 demand source: {self.source}")


#: 자료 품질이 어디서 왔는지. 측정한 표본 평균인지, 사용자 입력 대체 경로의 가정값인지.
QualityBasis = Literal["pos_sample_mean", "assumed_for_user_input"]
#: 사용자 입력만으로 예측할 때 쓰는 품질 가정값이다. 측정한 값이 아니다.
USER_INPUT_ASSUMED_QUALITY = 0.5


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
    # 자료 품질이다. 예측이 맞을 확률이 아니다(RM-08). 근거 표본의 평균 품질이거나, 사용자 입력
    # 대체 경로에서는 정해 둔 가정값이다. `quality_basis`가 어느 쪽인지 밝힌다.
    data_quality: float
    quality_basis: QualityBasis
    sample_count: int
    degraded: bool
    reason: str = ""
    # 실제값과 비교한 오차(비율). 비교 전에는 모르므로 `None`이고, 모르는 값을 숫자로 채우지 않는다.
    forecast_error: float | None = None
    forecast_id: str | None = None
    horizon_days: int = 7
    target_start: date | None = None
    target_end: date | None = None
    training_cutoff: date | None = None
    date_coverage: Literal["all", "partial", "none"] = "none"
    model_version: str = "daily-mean-v1"
    issued_at: datetime | None = None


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
    basis: QualityBasis
    if pos_samples and pos_quality >= quality_threshold:
        samples, source, degraded, quality, basis = (
            pos_samples,
            "pos",
            False,
            pos_quality,
            "pos_sample_mean",
        )
    elif user_samples:
        samples, source, degraded, quality, basis = (
            user_samples,
            "user_input",
            True,
            USER_INPUT_ASSUMED_QUALITY,
            "assumed_for_user_input",
        )
    else:
        return DemandForecast(
            tenant_id=tenant_id,
            active=False,
            source="disabled",
            peak_units=0,
            expected_units=0,
            staffing_headcount=0,
            order_units=0,
            seasonal_units=0,
            data_quality=round(pos_quality, 4),
            quality_basis="pos_sample_mean",
            sample_count=0,
            degraded=True,
            reason="POS quality below threshold and USER-INPUT fallback missing",
            horizon_days=order_days,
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
        data_quality=round(quality, 4),
        quality_basis=basis,
        sample_count=len(samples),
        degraded=degraded,
        horizon_days=order_days,
    )


#: 자료 행 중 기준일이 있는 범위. `all` 전부, `partial` 일부, `none` 하나도 없음.
LocationDateCoverage = Literal["all", "partial", "none"]
#: 시나리오 숫자의 근거. 입력한 가정으로 계산한 추정이며 실제 관측값이 아니다.
LocationEstimateBasis = Literal["assumption_estimate"]
#: 가장 오래된 자료 기준일이 이 일수를 넘으면 오래된 자료로 표시한다(제품 결정 대기).
LOCATION_STALE_AFTER_DAYS = 365


@dataclass(frozen=True)
class LocationSourceRef:
    """자료 한 건의 출처 이름과 기준일. 기준일을 모르면 `observed_on`은 `None`이다."""

    source: str
    observed_on: date | None = None


def _oldest_observed_on(sources: tuple[LocationSourceRef, ...]) -> date | None:
    dated = [ref.observed_on for ref in sources if ref.observed_on is not None]
    return min(dated) if dated else None


@dataclass(frozen=True)
class LocationFreshness:
    data_as_of: date | None
    age_days: int | None
    #: 기준일이 하나도 없으면 오래됐는지 알 수 없으므로 `None`이다. `False`로 접지 않는다.
    stale: bool | None
    date_coverage: LocationDateCoverage


def evaluate_location_freshness(
    sources: tuple[LocationSourceRef, ...], *, today: date
) -> LocationFreshness:
    """자료 행의 기준일로 신선도를 계산한다. `today`는 호출자가 주입한 기준 날짜이다."""
    dated = [ref.observed_on for ref in sources if ref.observed_on is not None]
    if not dated:
        return LocationFreshness(None, None, None, "none")
    if max(dated) > today:
        raise InvalidValue("자료 기준일은 오늘 이후일 수 없음")
    oldest = min(dated)
    age_days = (today - oldest).days
    coverage: LocationDateCoverage = "all" if len(dated) == len(sources) else "partial"
    return LocationFreshness(oldest, age_days, age_days > LOCATION_STALE_AFTER_DAYS, coverage)


@dataclass(frozen=True)
class LocationFact:
    tenant_id: str
    address: str
    competitor_count: int
    footfall_per_day: int
    households: int
    avg_rent_krw: int
    source: str
    #: 이 자료를 조사·발표한 기준일. 모르면 `None`으로 두며, 요청 시각으로 대신 채우지 않는다.
    observed_on: date | None = None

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
    #: 이 브리프를 이룬 자료 행의 출처와 기준일. 기준일 도입 전에 저장된 브리프는 빈 튜플이다.
    sources: tuple[LocationSourceRef, ...] = ()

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

    @property
    def data_as_of(self) -> date | None:
        return _oldest_observed_on(self.sources)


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
        sources=tuple(
            dict.fromkeys(LocationSourceRef(fact.source, fact.observed_on) for fact in facts)
        ),
    )


@dataclass(frozen=True)
class LocationScenario:
    tenant_id: str
    address: str
    monthly_sales_krw: int
    monthly_rent_krw: int
    operating_margin_krw: int
    assumptions: tuple[str, ...]
    #: 계산에 쓴 브리프의 출처·기준일. 시나리오를 만든 시각이 아니라 원천 자료의 값이다.
    sources: tuple[LocationSourceRef, ...] = ()
    estimate_basis: LocationEstimateBasis = "assumption_estimate"

    @property
    def data_as_of(self) -> date | None:
        return _oldest_observed_on(self.sources)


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
        sources=brief.sources,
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
