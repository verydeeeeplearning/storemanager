"""P71-F025: 에이전트가 선언한 마진 주장을 도구 결과 근거와 대조하는 결정론 규칙."""

import pytest
from src.domain.services.margin_explanation import (
    DeclaredMarginClaim,
    ground_declared_margin_claims,
    margin_evidence_from_projection,
    render_margin_claim_text,
)

REF = "margin-day:2026-10-09"


def _projection(**overrides: object) -> dict[str, object]:
    data: dict[str, object] = {
        "business_date": "2026-10-09",
        "total_sales_krw": 180000,
        "total_direct_ingredient_cost_krw": 48000,
        "direct_cost_margin_rate": 0.733333,
        "forbidden_claims": ["operating_profit", "settlement_complete", "cash_reconciled"],
    }
    projection: dict[str, object] = {
        "schema_version": "manager-work-context.v1",
        "feature_id": "F05",
        "coverage": "complete",
        "data": data,
        "missing_inputs": [],
    }
    projection.update(overrides)
    return projection


def _declared(key: str, value: object, ref: str = REF) -> DeclaredMarginClaim:
    return DeclaredMarginClaim(claim_key=key, value=value, evidence_ref=ref)  # type: ignore[arg-type]


def _answer(*claims: DeclaredMarginClaim) -> str:
    return " ".join(render_margin_claim_text(c.claim_key, c.value) for c in claims)


def test_projection_becomes_evidence_with_derived_margin_and_stable_reference() -> None:
    evidence = margin_evidence_from_projection(_projection())

    assert evidence is not None
    assert evidence.evidence_ref == REF
    assert dict(evidence.facts) == {
        "direct_cost_margin_krw": 132000,
        "direct_cost_margin_rate": 0.733333,
    }
    assert evidence.complete is True
    assert evidence.stale is False


@pytest.mark.parametrize(
    ("coverage", "complete", "stale"),
    [("partial", False, False), ("stale", True, True)],
)
def test_partial_or_stale_coverage_is_carried_into_the_evidence(
    coverage: str, complete: bool, stale: bool
) -> None:
    evidence = margin_evidence_from_projection(_projection(coverage=coverage))

    assert evidence is not None
    assert (evidence.complete, evidence.stale) == (complete, stale)


def test_projection_without_a_margin_or_for_another_workload_has_no_evidence() -> None:
    blocked = _projection(coverage="unknown")
    blocked["data"] = {"business_date": "2026-10-09", "direct_cost_margin_rate": None}

    assert margin_evidence_from_projection(blocked) is None
    assert margin_evidence_from_projection(_projection(feature_id="F03")) is None
    assert margin_evidence_from_projection({"feature_id": "F05", "data": "not-a-mapping"}) is None


def test_claims_equal_to_the_evidence_and_quoted_in_the_answer_are_grounded() -> None:
    evidence = margin_evidence_from_projection(_projection())
    claims = (
        _declared("direct_cost_margin_krw", 132000),
        _declared("direct_cost_margin_rate", 0.733333),
    )

    result = ground_declared_margin_claims(
        evidence=(evidence,), declared=claims, answer_text="어제 마진입니다. " + _answer(*claims)
    )

    assert result.status == "grounded"
    assert result.reason_codes == ()
    assert result.evidence_refs == (REF,)


def test_a_number_that_differs_from_the_evidence_abstains_with_a_reason_code() -> None:
    evidence = margin_evidence_from_projection(_projection())
    claim = _declared("direct_cost_margin_krw", 150000)

    result = ground_declared_margin_claims(
        evidence=(evidence,), declared=(claim,), answer_text=_answer(claim)
    )

    assert result.status == "abstained"
    assert result.reason_codes == ("numeric_mismatch",)
    assert result.claims == ()


@pytest.mark.parametrize(
    "claim_key",
    ["operating_profit", "settlement_complete", "cash_reconciled", "cause_confirmed"],
)
def test_forbidden_or_causal_claims_are_outside_the_vocabulary_and_abstain(
    claim_key: str,
) -> None:
    evidence = margin_evidence_from_projection(_projection())

    result = ground_declared_margin_claims(
        evidence=(evidence,),
        declared=(_declared(claim_key, 132000),),
        answer_text="영업이익은 132000원이며 단가 상승이 원인으로 확정됐습니다.",
    )

    assert result.status == "abstained"
    assert result.reason_codes == ("claim_outside_vocabulary",)


def test_a_wrong_value_type_or_an_unknown_reference_abstains_instead_of_raising() -> None:
    evidence = margin_evidence_from_projection(_projection())
    wrong_type = _declared("missing_recipe", 1)
    unknown = _declared("direct_cost_margin_krw", 132000, ref="margin-day:2026-01-01")

    typed = ground_declared_margin_claims(
        evidence=(evidence,), declared=(wrong_type,), answer_text="레시피 누락"
    )
    unseen = ground_declared_margin_claims(
        evidence=(evidence,), declared=(unknown,), answer_text=_answer(unknown)
    )

    assert typed.reason_codes == ("claim_value_type",)
    assert unseen.reason_codes == ("unknown_evidence",)


def test_a_claim_sentence_missing_from_the_answer_abstains() -> None:
    evidence = margin_evidence_from_projection(_projection())
    claim = _declared("direct_cost_margin_krw", 132000)

    result = ground_declared_margin_claims(
        evidence=(evidence,), declared=(claim,), answer_text="마진이 130000원입니다."
    )

    assert result.status == "abstained"
    assert result.reason_codes == ("claim_text_not_in_answer",)


def test_partial_evidence_abstains_even_when_the_number_matches() -> None:
    evidence = margin_evidence_from_projection(_projection(coverage="partial"))
    claim = _declared("direct_cost_margin_krw", 132000)

    result = ground_declared_margin_claims(
        evidence=(evidence,), declared=(claim,), answer_text=_answer(claim)
    )

    assert result.status == "abstained"
    assert result.reason_codes == ("incomplete_evidence",)
