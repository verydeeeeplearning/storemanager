from datetime import UTC, datetime

import pytest
from src.application.use_cases.phase2_growth import (
    build_customer_segment,
    build_monitor_alerts,
    build_monitor_snapshot,
    campaign_approval_payload_hash,
    draft_review_reply,
    draft_sns_content,
    ingest_reviews,
    publish_google_reply,
    publish_instagram,
    research_location,
    run_demand_forecast,
    run_kakao_campaign,
    schedule_instagram,
    simulate_location_scenario,
)
from src.domain.entities.phase2_growth import (
    BrandVoice,
    Campaign,
    Customer,
    DemandSample,
    LocationBrief,
    LocationFact,
    ResearchSubagentContract,
    Review,
    ReviewReply,
    SeasonEvent,
    SnsDraft,
    StoreKpi,
    WeatherForecast,
)
from src.domain.errors import (
    ConsentRequired,
    CrossTenantAccess,
    ExecutorRequired,
    InvalidValue,
    PermissionDenied,
    SubagentPolicyError,
)
from src.domain.value_objects.approval import ApprovalContract, ExactApproval

TENANT = "tenant-a"
OTHER = "tenant-b"
VOICE = BrandVoice(TENANT, tone="따뜻하고 간결하게", signature="내 가게 드림")


def _campaign_approval(
    campaign: Campaign,
    segment,
    *,
    contract: ApprovalContract = ApprovalContract.A1,
) -> ExactApproval:
    return ExactApproval(
        approval_ref=f"approval:{campaign.campaign_id}",
        contract=contract,
        tenant_id=TENANT,
        target_kind="campaign_dispatch",
        target_id=campaign.campaign_id,
        payload_hash=campaign_approval_payload_hash(campaign, segment),
    )


def _review(*, tenant_id: str = TENANT, platform: str = "google", rating: int = 5) -> Review:
    return Review(
        tenant_id=tenant_id,
        store_id="store-1",
        review_id=f"{platform}-{rating}",
        platform=platform,
        rating=rating,
        text="커피가 맛있어요",
    )


def test_review_ingest_deduplicates_and_draft_uses_brand_voice():
    review = _review()
    assert ingest_reviews(TENANT, (review, review)) == (review,)

    happy = draft_review_reply(TENANT, review, VOICE)
    unhappy = draft_review_reply(TENANT, _review(rating=1), VOICE)
    assert happy.platform == "google"
    assert "따뜻하고 간결하게" in happy.draft
    assert "감사" in happy.draft
    assert "불편" in unhappy.draft
    assert happy.draft.endswith("내 가게 드림")


def test_google_publish_is_approved_idempotent_and_google_only():
    calls: list[tuple[str, str]] = []

    def publish(reply: ReviewReply, key: str) -> str:
        calls.append((reply.review_id, key))
        return "google:reply-1"

    reply = draft_review_reply(TENANT, _review(), VOICE)
    assert (
        publish_google_reply(
            TENANT,
            reply,
            approval_ref="approval:1",
            idempotency_key="review:1",
            publish=publish,
        )
        == "google:reply-1"
    )
    assert calls == [(reply.review_id, "review:1")]

    for kwargs in (
        {"approval_ref": "", "idempotency_key": "review:2"},
        {"approval_ref": "approval:2", "idempotency_key": ""},
    ):
        with pytest.raises(PermissionDenied):
            publish_google_reply(TENANT, reply, publish=publish, **kwargs)
    non_google = draft_review_reply(TENANT, _review(platform="naver"), VOICE)
    with pytest.raises(PermissionDenied):
        publish_google_reply(
            TENANT,
            non_google,
            approval_ref="approval:3",
            idempotency_key="review:3",
            publish=publish,
        )
    assert len(calls) == 1


def test_sns_draft_schedule_and_instagram_publish_guards():
    draft = draft_sns_content(
        TENANT,
        VOICE,
        subject="여름 신메뉴",
        hashtags=("신메뉴", "서리단"),
        suggested_hour=18,
    )
    assert draft.caption.startswith("따뜻하고 간결하게")
    assert draft.hashtags == ("#신메뉴", "#서리단")

    when = datetime(2026, 7, 15, 18, tzinfo=UTC)
    schedule = schedule_instagram(
        TENANT,
        draft,
        account_id="ig-1",
        scheduled_at=when,
        consent_ref="consent:ig-1",
        idempotency_key="ig:post-1",
    )
    calls: list[str] = []
    with pytest.raises(PermissionDenied):
        publish_instagram(TENANT, schedule, approval_ref="", publish=lambda *_: "bad")
    assert (
        publish_instagram(
            TENANT,
            schedule,
            approval_ref="approval:ig-1",
            publish=lambda item, key: calls.append(key) or "ig:media-1",
        )
        == "ig:media-1"
    )
    assert calls == ["ig:post-1"]

    with pytest.raises(ConsentRequired):
        schedule_instagram(
            TENANT,
            draft,
            account_id="ig-1",
            scheduled_at=when,
            consent_ref="",
            idempotency_key="ig:post-2",
        )


def test_customer_segment_requires_consent_opt_in_visits_and_frequency_room():
    customers = (
        Customer(TENANT, "ok", visits=5, consent_ref="consent:ok"),
        Customer(TENANT, "few", visits=1, consent_ref="consent:few"),
        Customer(TENANT, "out", visits=8, consent_ref="consent:out", opted_out=True),
        Customer(TENANT, "no-consent", visits=8),
        Customer(TENANT, "capped", visits=8, consent_ref="consent:c", sends_in_period=2),
    )
    segment = build_customer_segment(TENANT, customers, min_visits=3, frequency_cap=2)
    assert segment.customer_ids == ("ok",)

    duplicate = build_customer_segment(
        TENANT, (customers[0], customers[0]), min_visits=3, frequency_cap=2
    )
    assert duplicate.customer_ids == ("ok",)


def test_kakao_campaign_enforces_template_approval_quiet_hours_frequency_and_optout():
    customers = (
        Customer(TENANT, "c1", visits=5, consent_ref="consent:c1"),
        Customer(TENANT, "c2", visits=5, consent_ref="consent:c2"),
    )
    segment = build_customer_segment(TENANT, customers, min_visits=2, frequency_cap=2)
    campaign = Campaign(
        tenant_id=TENANT,
        campaign_id="camp-1",
        template_id="tpl-approved",
        message="이번 주 단골 혜택",
        frequency_cap=2,
        template_approved=True,
    )
    sent: list[str] = []
    approval = _campaign_approval(campaign, segment)

    result = run_kakao_campaign(
        TENANT,
        campaign,
        segment,
        customers,
        approval=approval,
        local_hour=14,
        kill_switch=False,
        send=lambda customer, _campaign, key: sent.append(key) or f"kakao:{customer.customer_id}",
    )
    assert result.delivered_customer_ids == ("c1", "c2")
    assert sent == ["camp-1:c1", "camp-1:c2"]

    for effective_approval, hour, kill_switch in (
        (_campaign_approval(campaign, segment, contract=ApprovalContract.A0), 14, False),
        (approval, 23, False),
        (approval, 14, True),
    ):
        with pytest.raises(PermissionDenied):
            run_kakao_campaign(
                TENANT,
                campaign,
                segment,
                customers,
                approval=effective_approval,
                local_hour=hour,
                kill_switch=kill_switch,
                send=lambda *_: pytest.fail("guard 뒤 callback이 실행됨"),
            )
    with pytest.raises(PermissionDenied):
        unapproved_template = Campaign(
            TENANT, "camp-2", "tpl-x", "x", 1, template_approved=False
        )
        run_kakao_campaign(
            TENANT,
            unapproved_template,
            segment,
            customers,
            approval=_campaign_approval(unapproved_template, segment),
            local_hour=14,
            kill_switch=False,
            send=lambda *_: pytest.fail("미승인 template callback 실행"),
        )


def test_kakao_campaign_rechecks_stale_segment_before_each_send():
    segment = build_customer_segment(
        TENANT,
        (
            Customer(TENANT, "out", 3, "consent:out"),
            Customer(TENANT, "capped", 3, "consent:capped"),
        ),
        min_visits=1,
        frequency_cap=2,
    )
    current = (
        Customer(TENANT, "out", 3, "consent:out", opted_out=True),
        Customer(TENANT, "capped", 3, "consent:capped", sends_in_period=2),
    )
    campaign = Campaign(TENANT, "camp", "tpl", "message", 2, template_approved=True)
    result = run_kakao_campaign(
        TENANT,
        campaign,
        segment,
        current,
        approval=_campaign_approval(campaign, segment),
        local_hour=14,
        kill_switch=False,
        send=lambda *_: pytest.fail("철회/빈도 cap 고객에게 발송됨"),
    )
    assert result.delivered_customer_ids == ()


def test_campaign_approval_is_invalidated_when_copy_changes():
    customers = (Customer(TENANT, "c1", visits=5, consent_ref="consent:c1"),)
    segment = build_customer_segment(TENANT, customers, min_visits=2, frequency_cap=2)
    original = Campaign(TENANT, "camp", "tpl", "original", 2, template_approved=True)
    approval = _campaign_approval(original, segment)

    with pytest.raises(PermissionDenied, match="immutable"):
        run_kakao_campaign(
            TENANT,
            Campaign(TENANT, "camp", "tpl", "changed", 2, template_approved=True),
            segment,
            customers,
            approval=approval,
            local_hour=14,
            kill_switch=False,
            send=lambda *_: pytest.fail("changed payload was dispatched"),
        )


def test_store_heatmap_and_weather_season_alerts_are_l0_read_models():
    snapshot = build_monitor_snapshot(
        TENANT,
        (
            StoreKpi(TENANT, "store-b", fulfillment_rate=0.8, sales_krw=200_000, claims=2),
            StoreKpi(TENANT, "store-a", fulfillment_rate=1.0, sales_krw=300_000, claims=0),
        ),
    )
    assert tuple(cell.store_id for cell in snapshot.cells) == ("store-a", "store-b")
    assert snapshot.cells[0].health_score == 1.0
    assert snapshot.cells[1].health_score == 0.7
    assert snapshot.total_sales_krw == 500_000

    alerts = build_monitor_alerts(
        TENANT,
        (WeatherForecast(TENANT, "store-a", precipitation_prob_pct=80, temperature_c=31),),
        (SeasonEvent(TENANT, "복날", days_until=5),),
        season_lead_days=7,
    )
    assert {(alert.kind, alert.autonomy_level) for alert in alerts} == {
        ("weather", "L0"),
        ("season", "L0"),
    }


def test_demand_forecast_uses_quality_pos_then_user_fallback_and_can_disable():
    pos = (
        DemandSample(TENANT, "12:00", units=30, quality_score=0.9, source="pos"),
        DemandSample(TENANT, "13:00", units=10, quality_score=0.9, source="pos"),
    )
    forecast = run_demand_forecast(
        TENANT, pos, (), quality_threshold=0.8, units_per_staff=10, order_days=2
    )
    assert forecast.active and forecast.source == "pos"
    assert forecast.staffing_headcount == 3
    assert forecast.order_units == 40
    assert forecast.seasonal_units == 20

    low_pos = (DemandSample(TENANT, "12:00", 99, 0.3, "pos"),)
    user = (DemandSample(TENANT, "12:00", 12, 1.0, "user_input"),)
    fallback = run_demand_forecast(TENANT, low_pos, user, units_per_staff=10)
    assert fallback.active and fallback.source == "user_input" and fallback.degraded
    assert fallback.staffing_headcount == 2

    disabled = run_demand_forecast(TENANT, low_pos, ())
    assert not disabled.active and disabled.source == "disabled"
    assert "quality" in disabled.reason


def test_location_research_is_read_only_and_scenario_exposes_assumptions():
    contract = ResearchSubagentContract(
        tenant_id=TENANT,
        address="서울시 성동구",
        allowed_tools=("region_api_fetch", "molit_fetch", "okf_view"),
    )
    seen: list[ResearchSubagentContract] = []

    brief = research_location(
        TENANT,
        contract,
        research=lambda request: (
            seen.append(request)
            or (
                LocationFact(TENANT, request.address, 8, 400, 1_200, 3_000_000, "semas"),
                LocationFact(TENANT, request.address, 4, 200, 800, 3_000_000, "molit"),
            )
        ),
    )
    assert seen == [contract]
    assert brief.competitor_count == 12
    assert brief.footfall_per_day == 600
    assert brief.households == 2_000

    scenario = simulate_location_scenario(
        TENANT,
        brief,
        conversion_rate=0.1,
        average_ticket_krw=10_000,
        open_days=30,
        variable_cost_rate=0.4,
    )
    assert scenario.monthly_sales_krw == 18_000_000
    assert scenario.operating_margin_krw == 7_800_000
    assert "conversion_rate=0.1" in scenario.assumptions

    with pytest.raises(SubagentPolicyError):
        ResearchSubagentContract(TENANT, "서울", ("region_api_fetch", "state_commit"))
    with pytest.raises(SubagentPolicyError):
        ResearchSubagentContract(TENANT, "서울", ("region_api_fetch",), max_action_risk_tier="R2")


def test_every_external_entrypoint_fails_closed_without_executor():
    reply = draft_review_reply(TENANT, _review(), VOICE)
    with pytest.raises(ExecutorRequired):
        publish_google_reply(
            TENANT,
            reply,
            approval_ref="approval",
            idempotency_key="key",
            publish=None,
        )

    draft = SnsDraft(TENANT, "caption", ("#tag",), 10)
    schedule = schedule_instagram(
        TENANT,
        draft,
        account_id="ig",
        scheduled_at=datetime(2026, 7, 15, tzinfo=UTC),
        consent_ref="consent",
        idempotency_key="ig:key",
    )
    with pytest.raises(ExecutorRequired):
        publish_instagram(TENANT, schedule, approval_ref="approval", publish=None)

    customer = Customer(TENANT, "c", 3, "consent:c")
    segment = build_customer_segment(TENANT, (customer,), min_visits=1, frequency_cap=1)
    campaign = Campaign(TENANT, "camp", "tpl", "message", 1, template_approved=True)
    with pytest.raises(ExecutorRequired):
        run_kakao_campaign(
            TENANT,
            campaign,
            segment,
            (customer,),
            approval=_campaign_approval(campaign, segment),
            local_hour=14,
            kill_switch=False,
            send=None,
        )

    contract = ResearchSubagentContract(TENANT, "서울", ("region_api_fetch",))
    with pytest.raises(ExecutorRequired):
        research_location(TENANT, contract, research=None)


def test_research_callback_cannot_return_cross_tenant_facts():
    contract = ResearchSubagentContract(TENANT, "서울", ("region_api_fetch",))
    with pytest.raises(CrossTenantAccess):
        research_location(
            TENANT,
            contract,
            research=lambda _: (LocationFact(OTHER, "서울", 1, 1, 1, 1, "x"),),
        )


def test_entrypoints_reject_cross_tenant_objects_before_callbacks():
    other_voice = BrandVoice(OTHER, "tone", "sig")
    other_review = _review(tenant_id=OTHER)
    with pytest.raises(CrossTenantAccess):
        draft_review_reply(TENANT, other_review, other_voice)

    with pytest.raises(CrossTenantAccess):
        build_monitor_snapshot(TENANT, (StoreKpi(OTHER, "s", 1.0, 0, 0),))

    with pytest.raises(CrossTenantAccess):
        run_demand_forecast(TENANT, (DemandSample(OTHER, "12", 1, 1.0, "pos"),), ())

    with pytest.raises(CrossTenantAccess):
        research_location(
            TENANT,
            ResearchSubagentContract(OTHER, "서울", ("region_api_fetch",)),
            research=lambda *_: pytest.fail("tenant guard 뒤 callback이 실행됨"),
        )


@pytest.mark.parametrize(
    "factory",
    (
        lambda: Review(TENANT, "s", "r", "google", 0, "x"),
        lambda: Customer(TENANT, "c", visits=-1),
        lambda: StoreKpi(TENANT, "s", fulfillment_rate=1.1, sales_krw=0, claims=0),
        lambda: DemandSample(TENANT, "12", units=-1, quality_score=1.0, source="pos"),
        lambda: LocationFact(TENANT, "서울", -1, 0, 0, 0, "x"),
    ),
)
def test_domain_rejects_invalid_boundary_values(factory):
    with pytest.raises(InvalidValue):
        factory()


def test_location_scenario_rejects_cross_tenant_brief():
    brief = LocationBrief(OTHER, "서울", 1, 100, 1_000, 1_000_000, 1, "")
    with pytest.raises(CrossTenantAccess):
        simulate_location_scenario(
            TENANT,
            brief,
            conversion_rate=0.1,
            average_ticket_krw=10_000,
            open_days=30,
            variable_cost_rate=0.3,
        )
