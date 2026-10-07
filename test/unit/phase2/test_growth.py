from datetime import UTC, datetime

import pytest
from src.application.use_cases.phase2_growth import (
    build_customer_segment,
    build_monitor_snapshot,
    draft_review_reply,
    draft_sns_content,
    ingest_reviews,
    run_demand_forecast,
    schedule_instagram,
    simulate_location_scenario,
)
from src.domain.entities.phase2_growth import (
    BrandVoice,
    Customer,
    DemandSample,
    LocationBrief,
    LocationFact,
    ResearchSubagentContract,
    Review,
    StoreKpi,
    make_location_brief,
)
from src.domain.errors import (
    ConsentRequired,
    CrossTenantAccess,
    InvalidValue,
    SubagentPolicyError,
)

TENANT = "tenant-a"
OTHER = "tenant-b"
VOICE = BrandVoice(TENANT, tone="따뜻하고 간결하게", signature="내 가게 드림")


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


def test_sns_draft_and_instagram_schedule_guards():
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
    assert schedule.idempotency_key == "ig:post-1"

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


def test_store_heatmap_is_an_l0_read_model():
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


def test_location_scenario_exposes_assumptions_and_research_contract_is_read_only():
    contract = ResearchSubagentContract(
        tenant_id=TENANT,
        address="서울시 성동구",
        allowed_tools=("region_api_fetch", "molit_fetch", "okf_view"),
    )
    brief = make_location_brief(
        TENANT,
        (
            LocationFact(TENANT, contract.address, 8, 400, 1_200, 3_000_000, "semas"),
            LocationFact(TENANT, contract.address, 4, 200, 800, 3_000_000, "molit"),
        ),
    )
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


def test_entrypoints_reject_cross_tenant_objects():
    other_voice = BrandVoice(OTHER, "tone", "sig")
    other_review = _review(tenant_id=OTHER)
    with pytest.raises(CrossTenantAccess):
        draft_review_reply(TENANT, other_review, other_voice)

    with pytest.raises(CrossTenantAccess):
        build_monitor_snapshot(TENANT, (StoreKpi(OTHER, "s", 1.0, 0, 0),))

    with pytest.raises(CrossTenantAccess):
        run_demand_forecast(TENANT, (DemandSample(OTHER, "12", 1, 1.0, "pos"),), ())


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
