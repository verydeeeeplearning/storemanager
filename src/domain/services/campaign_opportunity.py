"""Deterministic F10 campaign opportunity gate; it never sends a campaign."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from src.domain.errors import InvalidValue

CampaignOutcome = Literal[
    "recommend_campaign",
    "observe_only",
    "do_not_campaign",
    "insufficient_data",
]


@dataclass(frozen=True)
class CampaignOpportunityInputs:
    forecast_quality: float | None
    forecast_is_stale: bool | None
    expected_demand_units: int | None
    capacity_units: int | None
    inventory_available: bool | None
    direct_cost_margin_floor_met: bool | None
    consented_audience_count: int | None
    quiet_hours_blocked: bool | None
    budget_available: bool | None
    recent_complaint_rate: float | None
    recent_opt_out_rate: float | None

    def __post_init__(self) -> None:
        for field in ("forecast_quality", "recent_complaint_rate", "recent_opt_out_rate"):
            value = getattr(self, field)
            if value is not None and not 0 <= value <= 1:
                raise InvalidValue(f"{field} must be between zero and one")
        for field in (
            "expected_demand_units",
            "capacity_units",
            "consented_audience_count",
        ):
            value = getattr(self, field)
            if value is not None and (isinstance(value, bool) or value < 0):
                raise InvalidValue(f"{field} must be a non-negative integer")


@dataclass(frozen=True)
class CampaignOpportunityDecision:
    outcome: CampaignOutcome
    reasons: tuple[str, ...]
    demand_gap_units: int | None
    confidence: float
    causal_claim_allowed: Literal[False] = False
    external_effect_count: Literal[0] = 0


def compose_campaign_opportunity(
    inputs: CampaignOpportunityInputs,
    *,
    minimum_forecast_quality: float = 0.6,
    minimum_demand_gap_units: int = 10,
    maximum_complaint_rate: float = 0.05,
    maximum_opt_out_rate: float = 0.05,
) -> CampaignOpportunityDecision:
    """Return a conservative campaign/no-campaign decision from frozen numeric facts."""

    if not 0 <= minimum_forecast_quality <= 1:
        raise InvalidValue("minimum_forecast_quality must be between zero and one")
    if minimum_demand_gap_units < 0:
        raise InvalidValue("minimum_demand_gap_units must be non-negative")

    required = {
        "forecast_quality": inputs.forecast_quality,
        "forecast_freshness": inputs.forecast_is_stale,
        "expected_demand": inputs.expected_demand_units,
        "capacity": inputs.capacity_units,
        "inventory_availability": inputs.inventory_available,
        "direct_cost_margin_floor": inputs.direct_cost_margin_floor_met,
        "consented_audience": inputs.consented_audience_count,
        "quiet_hours": inputs.quiet_hours_blocked,
        "budget": inputs.budget_available,
        "recent_complaint_rate": inputs.recent_complaint_rate,
        "recent_opt_out_rate": inputs.recent_opt_out_rate,
    }
    missing = tuple(f"{field}_missing" for field, value in required.items() if value is None)
    if missing:
        return CampaignOpportunityDecision("insufficient_data", missing, None, 0.0)
    assert inputs.forecast_quality is not None
    assert inputs.forecast_is_stale is not None
    assert inputs.expected_demand_units is not None
    assert inputs.capacity_units is not None
    assert inputs.inventory_available is not None
    assert inputs.direct_cost_margin_floor_met is not None
    assert inputs.consented_audience_count is not None
    assert inputs.quiet_hours_blocked is not None
    assert inputs.budget_available is not None
    assert inputs.recent_complaint_rate is not None
    assert inputs.recent_opt_out_rate is not None

    freshness_reasons: list[str] = []
    if inputs.forecast_is_stale:
        freshness_reasons.append("forecast_stale")
    if inputs.forecast_quality < minimum_forecast_quality:
        freshness_reasons.append("forecast_quality_below_threshold")
    if freshness_reasons:
        return CampaignOpportunityDecision(
            "insufficient_data",
            tuple(freshness_reasons),
            None,
            inputs.forecast_quality,
        )

    gap = max(inputs.capacity_units - inputs.expected_demand_units, 0)
    blockers: list[str] = []
    if not inputs.inventory_available:
        blockers.append("inventory_constraint")
    if not inputs.direct_cost_margin_floor_met:
        blockers.append("direct_cost_margin_floor_not_met")
    if inputs.consented_audience_count == 0:
        blockers.append("no_consented_audience")
    if inputs.quiet_hours_blocked:
        blockers.append("quiet_hours_blocked")
    if not inputs.budget_available:
        blockers.append("budget_unavailable")
    if inputs.recent_complaint_rate > maximum_complaint_rate:
        blockers.append("complaint_rate_too_high")
    if inputs.recent_opt_out_rate > maximum_opt_out_rate:
        blockers.append("opt_out_rate_too_high")
    if blockers:
        return CampaignOpportunityDecision(
            "do_not_campaign",
            tuple(blockers),
            gap,
            inputs.forecast_quality,
        )
    if gap < minimum_demand_gap_units:
        return CampaignOpportunityDecision(
            "observe_only",
            ("demand_gap_below_threshold",),
            gap,
            inputs.forecast_quality,
        )
    return CampaignOpportunityDecision(
        "recommend_campaign",
        ("deterministic_gates_passed",),
        gap,
        inputs.forecast_quality,
    )

