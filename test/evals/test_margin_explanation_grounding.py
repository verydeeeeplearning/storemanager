"""F05 bounded explanation grounding golden cases."""

from decimal import Decimal

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.margin_explanation import (
    MarginExplanationClaim,
    MarginExplanationEvidence,
    ground_margin_explanation,
    render_margin_claim_text,
)

pytestmark = [pytest.mark.cheap_grader]


def _evidence(**overrides: object) -> MarginExplanationEvidence:
    values = {
        "evidence_ref": "margin-input:menu-coffee:v3",
        "facts": {
            "unit_cost_change_percent": Decimal("12"),
            "direct_cost_margin_change_krw": -500,
        },
    }
    values.update(overrides)
    return MarginExplanationEvidence(**values)  # type: ignore[arg-type]


def test_exact_claims_and_numbers_keep_only_the_admitted_evidence_subset() -> None:
    claims = (
        MarginExplanationClaim(
            claim_key="unit_cost_change_percent",
            value=12,
            evidence_ref="margin-input:menu-coffee:v3",
            text=render_margin_claim_text("unit_cost_change_percent", 12),
        ),
        MarginExplanationClaim(
            claim_key="direct_cost_margin_change_krw",
            value=-500,
            evidence_ref="margin-input:menu-coffee:v3",
            text=render_margin_claim_text("direct_cost_margin_change_krw", -500),
        ),
    )

    result = ground_margin_explanation(evidence=(_evidence(),), claims=claims)

    assert result.status == "grounded"
    assert result.claims == claims
    assert result.evidence_refs == ("margin-input:menu-coffee:v3",)
    assert result.reason_codes == ()


def test_numeric_mismatch_or_unbacked_number_abstains_and_drops_draft() -> None:
    mismatch = MarginExplanationClaim(
        claim_key="unit_cost_change_percent",
        value=15,
        evidence_ref="margin-input:menu-coffee:v3",
        text=render_margin_claim_text("unit_cost_change_percent", 15),
    )
    extra_number = MarginExplanationClaim(
        claim_key="unit_cost_change_percent",
        value=12,
        evidence_ref="margin-input:menu-coffee:v3",
        text="원재료 단가가 12% 올랐고 마진은 5%입니다.",
    )

    mismatched = ground_margin_explanation(evidence=(_evidence(),), claims=(mismatch,))
    unbacked = ground_margin_explanation(
        evidence=(_evidence(),), claims=(extra_number,)
    )

    assert mismatched.status == "abstained"
    assert mismatched.reason_codes == ("numeric_mismatch",)
    assert "unsupported_numeric_token" in unbacked.reason_codes
    assert "unsupported_claim_text" in unbacked.reason_codes
    assert mismatched.claims == unbacked.claims == ()
    assert mismatched.evidence_refs == unbacked.evidence_refs == ()


def test_stale_or_incomplete_inputs_abstain_and_unknown_refs_hard_fail() -> None:
    claim = MarginExplanationClaim(
        claim_key="unit_cost_change_percent",
        value=12,
        evidence_ref="margin-input:menu-coffee:v3",
        text=render_margin_claim_text("unit_cost_change_percent", 12),
    )
    result = ground_margin_explanation(
        evidence=(_evidence(stale=True, complete=False),), claims=(claim,)
    )

    assert result.status == "abstained"
    assert result.reason_codes == ("incomplete_evidence", "stale_evidence")

    unknown = MarginExplanationClaim(
        claim_key="unit_cost_change_percent",
        value=12,
        evidence_ref="margin-input:unknown:v1",
        text=render_margin_claim_text("unit_cost_change_percent", 12),
    )
    with pytest.raises(InvalidValue, match="unknown evidence"):
        ground_margin_explanation(evidence=(_evidence(),), claims=(unknown,))


def test_profit_or_settlement_authority_is_outside_the_f05_vocabulary() -> None:
    with pytest.raises(InvalidValue, match="bounded vocabulary"):
        MarginExplanationClaim(
            claim_key="operating_profit",
            value=1000,
            evidence_ref="margin-input:menu-coffee:v3",
            text="영업이익은 1000원입니다.",
        )
    with pytest.raises(InvalidValue, match="wrong type"):
        MarginExplanationEvidence(
            evidence_ref="margin-input:menu-coffee:v3",
            facts={"missing_recipe": 1},
        )
