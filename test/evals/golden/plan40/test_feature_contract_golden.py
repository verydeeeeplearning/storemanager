"""Cheap deterministic graders over the PLAN_40 feature contract golden set."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from src.application.use_cases.phase2_operations import recommend_order_with_policy
from src.domain.entities.phase2_operations import InventoryPolicy, InventorySnapshotLine
from src.domain.services.campaign_opportunity import (
    CampaignOpportunityInputs,
    compose_campaign_opportunity,
)
from src.domain.services.margin_calc import compute_margin_report, compute_menu_margin
from src.domain.services.vacancy_candidates import (
    VacancyCandidateInput,
    rank_vacancy_candidates,
)

pytestmark = [pytest.mark.cheap_grader]

DATASET = Path(__file__).with_name("feature_contracts.json")
FEATURES = tuple(f"F{number:02d}" for number in range(1, 11))
REQUIRED_FIELDS = {
    "featureId",
    "capabilityId",
    "inputSnapshotRef",
    "expectedCaseOutcome",
    "expectedDecisionOrNoDecision",
    "expectedActionEnvelope",
    "expectedStateTransition",
    "expectedBlockedReason",
    "expectedCompletionEvidence",
    "expectedExternalEffectCount",
}


def _cases() -> list[dict[str, Any]]:
    return json.loads(DATASET.read_text(encoding="utf-8"))


def _case(feature_id: str) -> dict[str, Any]:
    return next(item for item in _cases() if item["featureId"] == feature_id)


def test_plan40_golden_set_has_one_complete_zero_effect_contract_per_feature() -> None:
    cases = _cases()

    assert tuple(item["featureId"] for item in cases) == FEATURES
    assert len({item["inputSnapshotRef"] for item in cases}) == len(cases)
    for item in cases:
        assert set(item) >= REQUIRED_FIELDS
        assert item["expectedExternalEffectCount"] == 0
        assert item["inputSnapshotRef"].startswith("golden:plan40:")


def test_f03_vacancy_golden_decision_is_replay_stable() -> None:
    case = _case("F03")
    candidates = tuple(
        VacancyCandidateInput(
            staff_id=row[0],
            availability_verified=row[1],
            has_committed_overlap=row[2],
            labor_violation_codes=tuple(row[3]),
            recent_burden_minutes=row[4],
        )
        for row in case["deterministicInput"]["candidates"]
    )

    first = rank_vacancy_candidates(candidates)
    replay = rank_vacancy_candidates(candidates)
    actual = {
        "eligibleOrder": [item.staff_id for item in first if item.eligible],
        "blockedStaff": [item.staff_id for item in first if not item.eligible],
    }

    assert first == replay
    assert actual == case["expectedDeterministicDecision"]


def test_f05_direct_cost_margin_golden_decision_matches_exact_formula() -> None:
    case = _case("F05")
    lines = tuple(
        compute_menu_margin(
            menu_id=row["menuId"],
            unit_cost_krw=row["unitCostKrw"],
            sell_price_krw=row["sellPriceKrw"],
            units_sold=row["unitsSold"],
        )
        for row in case["deterministicInput"]["lines"]
    )
    report = compute_margin_report(
        lines,
        tenant_id="golden-tenant",
        generated_at="2026-07-14T09:00:00+00:00",
    )
    actual = {
        "metricScope": report.metric_scope,
        "lossMenuIds": [line.menu_id for line in report.loss_lines],
        "totalDirectCostMarginKrw": report.total_direct_cost_margin_krw,
    }

    assert actual == case["expectedDeterministicDecision"]


def test_f07_inventory_golden_decision_matches_policy_rounding() -> None:
    case = _case("F07")
    values = case["deterministicInput"]
    inventory = values["inventory"]
    policy = values["policy"]
    projection = recommend_order_with_policy(
        tenant_id="golden-tenant",
        inventory=InventorySnapshotLine(
            tenant_id="golden-tenant",
            item_id="beans",
            quantity=inventory["quantity"],
            unit="kg",
            daily_usage_units=inventory["dailyUsageUnits"],
            unit_cost_krw=inventory["unitCostKrw"],
            confidence=1.0,
        ),
        policy=InventoryPolicy(
            tenant_id="golden-tenant",
            store_id="golden-store",
            item_id="beans",
            unit="kg",
            target_cover_days=policy["targetCoverDays"],
            safety_stock_units=policy["safetyStockUnits"],
            lead_time_days=policy["leadTimeDays"],
            pack_size=policy["packSize"],
            min_order_qty=policy["minOrderQty"],
            supplier_id="supplier:golden",
            version=1,
        ),
        as_of=date(2026, 7, 14),
    )
    actual = {
        "recommendedQuantity": projection.recommended_quantity,
        "expectedCostKrw": projection.expected_cost_krw,
        "roundingReason": projection.rounding_reason,
    }

    assert actual == case["expectedDeterministicDecision"]


def test_f10_campaign_golden_decision_is_non_causal_and_zero_effect() -> None:
    case = _case("F10")
    decision = compose_campaign_opportunity(
        CampaignOpportunityInputs(**case["deterministicInput"])
    )
    actual = {
        "outcome": decision.outcome,
        "demandGapUnits": decision.demand_gap_units,
        "causalClaimAllowed": decision.causal_claim_allowed,
    }

    assert actual == case["expectedDeterministicDecision"]
    assert decision.external_effect_count == case["expectedExternalEffectCount"]
