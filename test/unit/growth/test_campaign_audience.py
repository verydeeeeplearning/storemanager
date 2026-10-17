"""P71-F038: 수신거부와 동의 철회가 대상 목록에 남지 않게 하는 순수 규칙."""

from datetime import UTC, datetime, timedelta

import pytest
from src.domain.errors import InvalidValue
from src.domain.services.campaign_audience import (
    MAXIMUM_OPT_OUT_RATE,
    AudienceProfile,
    opt_out_rate,
    opt_out_rate_blocks_campaign,
    resolve_opt_out,
    withdrawn_profile_ids,
)
from src.domain.services.campaign_opportunity import (
    CampaignOpportunityInputs,
    compose_campaign_opportunity,
)

_NOW = datetime(2026, 7, 14, 3, tzinfo=UTC)
_EARLIER = _NOW - timedelta(hours=1)
_LATER = _NOW + timedelta(hours=1)


def _profile(profile_id: str, *, consented: bool = True, opted_out: bool = False):
    return AudienceProfile(profile_id, consented, opted_out)


def test_opt_out_rate_counts_opted_out_profiles_over_all_profiles() -> None:
    profiles = [_profile("a"), _profile("b", opted_out=True), _profile("c"), _profile("d")]

    assert opt_out_rate(profiles) == 0.25
    assert opt_out_rate([]) == 0.0


def test_the_rate_limit_is_exclusive_and_shared_with_the_opportunity_gate() -> None:
    assert not opt_out_rate_blocks_campaign(MAXIMUM_OPT_OUT_RATE)
    assert opt_out_rate_blocks_campaign(MAXIMUM_OPT_OUT_RATE + 0.000001)

    def decide(rate: float):
        return compose_campaign_opportunity(
            CampaignOpportunityInputs(
                forecast_quality=0.9,
                forecast_is_stale=False,
                expected_demand_units=20,
                capacity_units=50,
                inventory_available=True,
                direct_cost_margin_floor_met=True,
                consented_audience_count=12,
                quiet_hours_blocked=False,
                budget_available=True,
                recent_complaint_rate=0.0,
                recent_opt_out_rate=rate,
            )
        )

    assert decide(MAXIMUM_OPT_OUT_RATE).outcome == "recommend_campaign"
    assert "opt_out_rate_too_high" in decide(MAXIMUM_OPT_OUT_RATE + 0.01).reasons


def test_withdrawn_profiles_are_those_without_consent_or_opted_out_or_missing() -> None:
    current = [
        _profile("kept"),
        _profile("revoked", consented=False),
        _profile("refused", opted_out=True),
    ]

    assert withdrawn_profile_ids(["kept", "revoked", "refused", "gone"], current) == (
        "revoked",
        "refused",
        "gone",
    )
    assert withdrawn_profile_ids(["kept", "kept"], current) == ()
    assert withdrawn_profile_ids([], current) == ()


def test_a_new_opt_out_is_dated_now() -> None:
    assert resolve_opt_out(
        stored_opted_out=False,
        stored_opted_out_since=None,
        requested_opted_out=True,
        consent_recorded_at=None,
        now=_NOW,
    ) == (True, _NOW)


def test_repeating_an_opt_out_keeps_its_original_time() -> None:
    assert resolve_opt_out(
        stored_opted_out=True,
        stored_opted_out_since=_EARLIER,
        requested_opted_out=True,
        consent_recorded_at=None,
        now=_NOW,
    ) == (True, _EARLIER)


def test_a_sync_that_leaves_opt_out_false_does_not_clear_it() -> None:
    assert resolve_opt_out(
        stored_opted_out=True,
        stored_opted_out_since=_EARLIER,
        requested_opted_out=False,
        consent_recorded_at=None,
        now=_NOW,
    ) == (True, _EARLIER)


def test_a_consent_recorded_before_or_at_the_opt_out_does_not_clear_it() -> None:
    for recorded in (_EARLIER - timedelta(days=1), _EARLIER):
        assert resolve_opt_out(
            stored_opted_out=True,
            stored_opted_out_since=_EARLIER,
            requested_opted_out=False,
            consent_recorded_at=recorded,
            now=_NOW,
        ) == (True, _EARLIER)


def test_a_consent_recorded_after_the_opt_out_clears_it() -> None:
    assert resolve_opt_out(
        stored_opted_out=True,
        stored_opted_out_since=_EARLIER,
        requested_opted_out=False,
        consent_recorded_at=_LATER,
        now=_NOW,
    ) == (False, None)


def test_an_opt_out_without_a_recorded_time_is_never_cleared() -> None:
    assert resolve_opt_out(
        stored_opted_out=True,
        stored_opted_out_since=None,
        requested_opted_out=False,
        consent_recorded_at=_LATER,
        now=_NOW,
    ) == (True, None)


def test_a_profile_that_never_opted_out_stays_clear() -> None:
    assert resolve_opt_out(
        stored_opted_out=False,
        stored_opted_out_since=None,
        requested_opted_out=False,
        consent_recorded_at=None,
        now=_NOW,
    ) == (False, None)


def test_naive_datetimes_are_rejected() -> None:
    with pytest.raises(InvalidValue):
        resolve_opt_out(
            stored_opted_out=False,
            stored_opted_out_since=None,
            requested_opted_out=True,
            consent_recorded_at=None,
            now=datetime(2026, 7, 14, 3),
        )


def test_a_profile_needs_an_id() -> None:
    with pytest.raises(InvalidValue):
        AudienceProfile("", True, False)
