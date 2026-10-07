"""PLAN_12~17 최소 application entrypoints — 순수 계산 + 주입된 외부 실행 경계.

외부 게시·발송 함수(`publish_google_reply`, `publish_instagram`, `run_kakao_campaign`)와
모니터 알림·입지 조사 함수(`build_monitor_alerts`, `research_location`)는 `src/` 호출처가 없어
PLAN_70 Phase 2에서 지웠다. 필요하면 git 이력에서 복원한다.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from src.domain.entities.phase2_foundations import assert_no_raw_secrets
from src.domain.entities.phase2_growth import (
    BrandVoice,
    Customer,
    CustomerSegment,
    DemandForecast,
    DemandSample,
    InstagramSchedule,
    LocationBrief,
    LocationScenario,
    MonitorSnapshot,
    Review,
    ReviewBatch,
    ReviewConnection,
    ReviewReply,
    ReviewWebhookEvent,
    SnsDraft,
    StoreKpi,
    calculate_demand_forecast,
    consented_segment,
    make_location_scenario,
    make_monitor_snapshot,
    render_review_reply,
    render_sns_draft,
)
from src.domain.errors import (
    ConsentRequired,
    CrossTenantAccess,
    InvalidValue,
    PermissionDenied,
)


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


@dataclass(frozen=True)
class ReviewWebhookResult:
    """`accepted` 면 `batch` 가 있다. `duplicate` 는 **성공**이다 — 같은 이벤트가 두 번 왔다."""

    status: Literal["accepted", "duplicate"]
    batch: ReviewBatch | None


def ingest_review_webhook(
    *,
    tenant_id: str,
    connection: ReviewConnection,
    event: ReviewWebhookEvent,
    received_at: datetime,
    raw_body: bytes,
    payload: Mapping[str, Any],
    verify_signature: Callable[[str, bytes, str], bool],
    normalize: Callable[[ReviewWebhookEvent, Mapping[str, Any]], Sequence[Review]],
    persist_if_absent: Callable[[ReviewBatch], bool],
    max_age_seconds: int = 300,
) -> ReviewWebhookResult:
    """외부 리뷰 플랫폼 인입 (PLAN_60 P6.3 · A13).

    🔒 **순수하다.** 서명검증·정규화·영속은 전부 주입받는다 — `ingest_pos_webhook` 이
    세운 모양 그대로다. 그래야 DB 없이 이 계약 전체를 시험할 수 있고, 실제로 지금
    이 레포에는 테스트 Postgres 가 없다.

    🔒 **스코프는 연결에서 나온다.** `event.store_id`·`event.platform` 은 URL 이 가리킨
    연결에서 서버가 채운 값이고, 본문이 무엇을 주장하든 아래 대조가 어긋나면 거부한다.
    본문으로 매장을 정하면 서명 하나로 **남의 매장에 리뷰를 심을 수 있다.**

    ⚠️ 순서가 중요하다 — **서명 검증 전에는 본문을 신뢰하지 않는다.** 그래서 정규화는
    서명 뒤에 온다. 앞에 두면 서명 실패한 요청의 본문이 파서를 먼저 통과한다.
    """
    _tenant_guard(tenant_id, connection, event)
    if connection.store_id != event.store_id or connection.platform != event.platform:
        raise CrossTenantAccess("review connection does not own webhook store/platform")
    if not connection.consent_granted:
        raise ConsentRequired("review platform connection consent is required")
    if not raw_body or max_age_seconds <= 0:
        raise InvalidValue("review webhook body and positive replay window are required")
    assert_no_raw_secrets(payload)

    # 재생 공격 창. 미래로 30초까지는 시계 오차로 허용한다(POS 와 같은 값).
    age_seconds = (received_at - event.occurred_at).total_seconds()
    if age_seconds < -30 or age_seconds > max_age_seconds:
        raise InvalidValue("stale or future review webhook rejected")
    if not verify_signature(connection.webhook_secret_ref, raw_body, event.signature):
        raise PermissionDenied("review webhook signature verification failed")

    reviews = tuple(normalize(event, payload))
    if not reviews:
        raise InvalidValue("review webhook produced no reviews")
    seen: set[str] = set()
    for review in reviews:
        _tenant_guard(tenant_id, review)
        if review.store_id != event.store_id or review.platform != event.platform:
            raise CrossTenantAccess("normalized review escaped store/platform scope")
        if review.review_id in seen:
            raise InvalidValue("duplicate source review id inside webhook batch")
        seen.add(review.review_id)

    batch = ReviewBatch(
        tenant_id,
        event.store_id,
        event.platform,
        event.event_id,
        event.raw_payload_ref,
        reviews,
    )
    if not persist_if_absent(batch):
        return ReviewWebhookResult("duplicate", None)
    return ReviewWebhookResult("accepted", batch)


def draft_review_reply(tenant_id: str, review: Review, brand_voice: BrandVoice) -> ReviewReply:
    _tenant_guard(tenant_id, review, brand_voice)
    return render_review_reply(review, brand_voice)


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


def build_monitor_snapshot(tenant_id: str, kpis: Iterable[StoreKpi]) -> MonitorSnapshot:
    items = tuple(kpis)
    _tenant_guard(tenant_id, *items)
    return make_monitor_snapshot(tenant_id, items)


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
