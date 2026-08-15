"""Cost model formula."""

from src.domain.services.release_gates import monthly_cost_model


def test_cost_model_formula_matches_pricing():
    result = monthly_cost_model(
        store_count=40,
        base_infra=100,
        supabase_db=200,
        storage=30,
        egress=20,
        kakao=50,
        llm_in=70,
        llm_out=80,
        image_checks=40,
        observability=60,
        support=100,
        base_fee=1_000,
        per_store_fee=100,
    )

    assert result == {
        "cost_krw": 750,
        "mrr_krw": 5_000,
        "gross_margin_krw": 4_250,
    }
