"""Deterministic F10 campaign opportunity and do-not-campaign gate."""

from src.domain.services.campaign_opportunity import (
    CampaignOpportunityInputs,
    compose_campaign_opportunity,
)


def _inputs(**overrides):
    values = {
        "forecast_quality": 0.9,
        "forecast_is_stale": False,
        "expected_demand_units": 20,
        "capacity_units": 50,
        "inventory_available": True,
        "direct_cost_margin_floor_met": True,
        "consented_audience_count": 12,
        "quiet_hours_blocked": False,
        "budget_available": True,
        "recent_complaint_rate": 0.01,
        "recent_opt_out_rate": 0.01,
    }
    values.update(overrides)
    return CampaignOpportunityInputs(**values)


def test_campaign_opportunity_recommends_only_when_all_deterministic_gates_pass():
    result = compose_campaign_opportunity(_inputs())

    assert result.outcome == "recommend_campaign"
    assert result.demand_gap_units == 30
    assert result.causal_claim_allowed is False
    assert result.external_effect_count == 0


def test_campaign_opportunity_treats_missing_or_stale_sources_as_insufficient():
    missing = compose_campaign_opportunity(_inputs(inventory_available=None))
    stale = compose_campaign_opportunity(_inputs(forecast_is_stale=True))

    assert missing.outcome == "insufficient_data"
    assert "inventory_availability_missing" in missing.reasons
    assert stale.outcome == "insufficient_data"
    assert "forecast_stale" in stale.reasons


def test_campaign_opportunity_can_succeed_by_recommending_no_campaign():
    low_margin = compose_campaign_opportunity(
        _inputs(direct_cost_margin_floor_met=False)
    )
    complaints = compose_campaign_opportunity(
        _inputs(recent_complaint_rate=0.2)
    )
    no_consent = compose_campaign_opportunity(
        _inputs(consented_audience_count=0)
    )

    assert low_margin.outcome == "do_not_campaign"
    assert complaints.outcome == "do_not_campaign"
    assert no_consent.outcome == "do_not_campaign"


def test_campaign_opportunity_observes_when_there_is_no_material_demand_gap():
    result = compose_campaign_opportunity(
        _inputs(expected_demand_units=45, capacity_units=50)
    )

    assert result.outcome == "observe_only"
    assert result.demand_gap_units == 5

