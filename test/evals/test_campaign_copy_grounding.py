"""Deterministic copy grounding for exact F10 offer facts."""

import pytest
from pydantic import ValidationError
from src.infrastructure.api.growth import CampaignPlanBody


def _plan(**overrides):
    values = {
        "campaign_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        "expected_version": 0,
        "template_version": "kakao-template-v1",
        "message_body": "오늘 10% 혜택을 확인하세요.",
        "offer": {
            "benefit_type": "percent_discount",
            "benefit_value": 10,
            "message_fact_token": "10%",
            "menu_scope": ["menu:coffee"],
            "inventory_cap": 20,
            "valid_from": "2026-07-14T08:00:00+09:00",
            "valid_until": "2026-07-15T08:00:00+09:00",
            "budget_cap_krw": 100000,
            "margin_floor_rate": 0.2,
        },
        "scheduled_at": "2026-07-14T14:00:00+09:00",
        "expected_cost_krw": 50000,
        "idempotency_key": "f10-plan-grounding-1",
    }
    values.update(overrides)
    return CampaignPlanBody.model_validate(values)


def test_campaign_copy_accepts_only_the_exact_frozen_offer_number() -> None:
    assert _plan().offer.message_fact_token == "10%"

    with pytest.raises(ValidationError):
        _plan(message_body="오늘 20% 혜택을 확인하세요.")
    with pytest.raises(ValidationError):
        _plan(message_body="10% 혜택과 추가 5% 혜택을 확인하세요.")
    with pytest.raises(ValidationError):
        _plan(message_body="10% 혜택과 추가 5000원 혜택을 확인하세요.")


def test_campaign_preview_rejects_quiet_hours_and_budget_overrun() -> None:
    with pytest.raises(ValidationError):
        _plan(scheduled_at="2026-07-14T23:00:00+09:00")
    with pytest.raises(ValidationError):
        _plan(expected_cost_krw=100001)
