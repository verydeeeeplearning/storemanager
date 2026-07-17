"""PLAN_12~17 최소 application entrypoints — 순수 계산 + 주입된 외부 실행 경계."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from datetime import datetime
from typing import Any

from src.domain.entities.phase2_growth import (
    BrandVoice,
    Campaign,
    CampaignDispatch,
    Customer,
    CustomerSegment,
    DemandForecast,
    DemandSample,
    InstagramSchedule,
    LocationBrief,
    LocationFact,
    LocationScenario,
    MonitorAlert,
    MonitorSnapshot,
    ResearchSubagentContract,
    Review,
    ReviewReply,
    SeasonEvent,
    SnsDraft,
    StoreKpi,
    WeatherForecast,
    calculate_demand_forecast,
    consented_segment,
    make_location_brief,
    make_location_scenario,
    make_monitor_alerts,
    make_monitor_snapshot,
    render_review_reply,
    render_sns_draft,
)
from src.domain.errors import (
    ConsentRequired,
    CrossTenantAccess,
    ExecutorRequired,
    InvalidValue,
    PermissionDenied,
)
from src.domain.value_objects.approval import (
    ApprovalContract,
    ExactApproval,
    canonical_payload_hash,
)

ReviewPublisher = Callable[[ReviewReply, str], str]
InstagramPublisher = Callable[[InstagramSchedule, str], str]
CampaignSender = Callable[[Customer, Campaign, str], str]
LocationResearcher = Callable[[ResearchSubagentContract], Iterable[LocationFact]]


def _tenant_guard(tenant_id: str, *owned: Any) -> None:
    if not tenant_id.strip():
        raise InvalidValue("tenant_id 필수")
    for item in owned:
        if getattr(item, "tenant_id", None) != tenant_id:
            raise CrossTenantAccess(
                f"tenant scope 불일치: expected={tenant_id!r}, "
                f"actual={getattr(item, 'tenant_id', None)!r}"
            )


def _required(value: str, name: str) -> None:
    if not value.strip():
        raise InvalidValue(f"{name} 필수")


def ingest_reviews(tenant_id: str, reviews: Iterable[Review]) -> tuple[Review, ...]:
    """신규 리뷰를 tenant 범위에서 source id 기준 멱등 수집한다."""
    items = tuple(reviews)
    _tenant_guard(tenant_id, *items)
    unique: dict[tuple[str, str], Review] = {}
    for review in items:
        unique.setdefault((review.platform, review.review_id), review)
    return tuple(unique.values())


def draft_review_reply(tenant_id: str, review: Review, brand_voice: BrandVoice) -> ReviewReply:
    _tenant_guard(tenant_id, review, brand_voice)
    return render_review_reply(review, brand_voice)


def publish_google_reply(
    tenant_id: str,
    reply: ReviewReply,
    *,
    approval_ref: str,
    idempotency_key: str,
    publish: ReviewPublisher | None,
) -> str:
    """Google만 L2 승인 후 callback으로 게시한다. 나머지는 draft-only."""
    _tenant_guard(tenant_id, reply)
    if reply.platform != "google":
        raise PermissionDenied("Google 외 review platform은 draft-only")
    if not approval_ref or not idempotency_key:
        raise PermissionDenied("review publish는 approval_ref와 idempotency_key 필수")
    if publish is None:
        raise ExecutorRequired("review publish callback 필수")
    return publish(reply, idempotency_key)


def draft_sns_content(
    tenant_id: str,
    brand_voice: BrandVoice,
    *,
    subject: str,
    hashtags: Sequence[str] = (),
    suggested_hour: int = 18,
) -> SnsDraft:
    _tenant_guard(tenant_id, brand_voice)
    return render_sns_draft(brand_voice, subject, tuple(hashtags), suggested_hour)


def schedule_instagram(
    tenant_id: str,
    draft: SnsDraft,
    *,
    account_id: str,
    scheduled_at: datetime,
    consent_ref: str,
    idempotency_key: str,
) -> InstagramSchedule:
    """Instagram account 동의와 멱등키가 있는 내부 예약만 만든다."""
    _tenant_guard(tenant_id, draft)
    _required(account_id, "account_id")
    if not consent_ref:
        raise ConsentRequired("Instagram account publish consent 필수")
    _required(idempotency_key, "idempotency_key")
    if scheduled_at.tzinfo is None or scheduled_at.utcoffset() is None:
        raise InvalidValue("scheduled_at은 timezone-aware datetime")
    return InstagramSchedule(
        tenant_id, draft, account_id, scheduled_at, consent_ref, idempotency_key
    )


def publish_instagram(
    tenant_id: str,
    schedule: InstagramSchedule,
    *,
    approval_ref: str,
    publish: InstagramPublisher | None,
) -> str:
    """외부 Instagram 게시 callback은 승인 뒤에만 실행한다."""
    _tenant_guard(tenant_id, schedule, schedule.draft)
    if not approval_ref:
        raise PermissionDenied("Instagram publish approval_ref 필수")
    if publish is None:
        raise ExecutorRequired("Instagram publish callback 필수")
    return publish(schedule, schedule.idempotency_key)


def build_customer_segment(
    tenant_id: str,
    customers: Iterable[Customer],
    *,
    min_visits: int,
    frequency_cap: int,
) -> CustomerSegment:
    items = tuple(customers)
    _tenant_guard(tenant_id, *items)
    return consented_segment(tenant_id, items, min_visits=min_visits, frequency_cap=frequency_cap)


def campaign_approval_payload_hash(
    campaign: Campaign, segment: CustomerSegment
) -> str:
    """Canonical immutable audience+message bundle approved for one campaign."""

    return canonical_payload_hash(
        {
            "tenant_id": campaign.tenant_id,
            "campaign_id": campaign.campaign_id,
            "template_id": campaign.template_id,
            "message": campaign.message,
            "frequency_cap": campaign.frequency_cap,
            "customer_ids": list(segment.customer_ids),
        }
    )


def run_kakao_campaign(
    tenant_id: str,
    campaign: Campaign,
    segment: CustomerSegment,
    customers: Iterable[Customer],
    *,
    approval: ExactApproval,
    local_hour: int,
    kill_switch: bool,
    send: CampaignSender | None,
) -> CampaignDispatch:
    """동의 고객에게만 캠페인별 exact A1 승인 뒤 친구톡 callback을 실행한다."""
    items = tuple(customers)
    _tenant_guard(tenant_id, campaign, segment, *items)
    if not 0 <= local_hour <= 23:
        raise InvalidValue("local_hour는 0~23")
    if (
        approval.tenant_id != tenant_id
        or approval.contract is not ApprovalContract.A1
        or approval.target_kind != "campaign_dispatch"
        or approval.target_id != campaign.campaign_id
        or approval.payload_hash != campaign_approval_payload_hash(campaign, segment)
    ):
        raise PermissionDenied("campaign은 immutable audience/payload의 exact A1 승인 필요")
    if kill_switch or local_hour < 8 or local_hour >= 21:
        raise PermissionDenied("campaign quiet-hour/kill-switch guard")
    if not campaign.template_approved:
        raise PermissionDenied("미승인 Kakao template")
    if send is None:
        raise ExecutorRequired("Kakao send callback 필수")

    by_id = {customer.customer_id: customer for customer in items}
    delivered: list[str] = []
    refs: list[str] = []
    for customer_id in segment.customer_ids:
        customer = by_id.get(customer_id)
        if (
            customer is None
            or not customer.consent_ref
            or customer.opted_out
            or customer.sends_in_period >= campaign.frequency_cap
        ):
            continue
        key = f"{campaign.campaign_id}:{customer.customer_id}"
        refs.append(send(customer, campaign, key))
        delivered.append(customer.customer_id)
    return CampaignDispatch(tenant_id, tuple(delivered), tuple(refs))


def build_monitor_snapshot(tenant_id: str, kpis: Iterable[StoreKpi]) -> MonitorSnapshot:
    items = tuple(kpis)
    _tenant_guard(tenant_id, *items)
    return make_monitor_snapshot(tenant_id, items)


def build_monitor_alerts(
    tenant_id: str,
    weather: Iterable[WeatherForecast],
    seasons: Iterable[SeasonEvent],
    *,
    season_lead_days: int = 14,
) -> tuple[MonitorAlert, ...]:
    weather_items, season_items = tuple(weather), tuple(seasons)
    _tenant_guard(tenant_id, *weather_items, *season_items)
    return make_monitor_alerts(
        tenant_id,
        weather_items,
        season_items,
        season_lead_days=season_lead_days,
    )


def run_demand_forecast(
    tenant_id: str,
    pos_samples: Iterable[DemandSample],
    user_input_samples: Iterable[DemandSample],
    *,
    quality_threshold: float = 0.8,
    units_per_staff: int = 10,
    order_days: int = 7,
    season_multiplier: float = 1.0,
) -> DemandForecast:
    pos, user = tuple(pos_samples), tuple(user_input_samples)
    _tenant_guard(tenant_id, *pos, *user)
    if any(sample.source != "pos" for sample in pos):
        raise InvalidValue("pos_samples에는 source='pos'만 허용")
    if any(sample.source != "user_input" for sample in user):
        raise InvalidValue("user_input_samples에는 source='user_input'만 허용")
    return calculate_demand_forecast(
        tenant_id,
        pos,
        user,
        quality_threshold=quality_threshold,
        units_per_staff=units_per_staff,
        order_days=order_days,
        season_multiplier=season_multiplier,
    )


def research_location(
    tenant_id: str,
    contract: ResearchSubagentContract,
    *,
    research: LocationResearcher | None,
) -> LocationBrief:
    """read-only R1 contract를 통과한 주입 researcher 결과만 브리핑한다."""
    _tenant_guard(tenant_id, contract)
    if research is None:
        raise ExecutorRequired("location research callback 필수")
    facts = tuple(research(contract))
    _tenant_guard(tenant_id, *facts)
    return make_location_brief(tenant_id, facts)


def simulate_location_scenario(
    tenant_id: str,
    brief: LocationBrief,
    *,
    conversion_rate: float,
    average_ticket_krw: int,
    open_days: int,
    variable_cost_rate: float,
) -> LocationScenario:
    _tenant_guard(tenant_id, brief)
    return make_location_scenario(
        brief,
        conversion_rate=conversion_rate,
        average_ticket_krw=average_ticket_krw,
        open_days=open_days,
        variable_cost_rate=variable_cost_rate,
    )
