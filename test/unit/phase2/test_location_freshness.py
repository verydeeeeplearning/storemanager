"""P71-F042 입지 자료의 기준일·출처 계약.

점주가 오래된 자료를 현재 값으로 읽지 못하도록, 브리프와 시나리오는 실제 자료 행의
기준일(observed_on)과 출처를 싣는다. 기준일은 자료 행에서만 계산하며 요청 시각이나
현재 시각으로 채우지 않는다. 기준일이 없으면 비워 두고 '자료 없음'을 구분한다.
"""

from __future__ import annotations

from datetime import date

import pytest
from src.application.use_cases.phase2_growth import simulate_location_scenario
from src.domain.entities.phase2_growth import (
    LOCATION_STALE_AFTER_DAYS,
    LocationFact,
    LocationSourceRef,
    evaluate_location_freshness,
    make_location_brief,
)
from src.domain.errors import InvalidValue

TENANT = "tenant-a"
ADDRESS = "서울시 성동구 성수동"


def _fact(source: str, observed_on: date | None, footfall: int = 400) -> LocationFact:
    return LocationFact(
        TENANT, ADDRESS, 8, footfall, 1_200, 3_000_000, source, observed_on=observed_on
    )


def test_brief_data_as_of_is_the_oldest_observed_date_of_its_source_rows():
    brief = make_location_brief(
        TENANT,
        (_fact("semas", date(2026, 3, 1)), _fact("molit", date(2025, 1, 10))),
    )

    assert brief.data_as_of == date(2025, 1, 10)
    assert brief.sources == (
        LocationSourceRef("semas", date(2026, 3, 1)),
        LocationSourceRef("molit", date(2025, 1, 10)),
    )


def test_brief_without_any_observed_date_has_no_data_as_of():
    brief = make_location_brief(TENANT, (_fact("semas", None), _fact("molit", None)))

    assert brief.data_as_of is None
    assert all(ref.observed_on is None for ref in brief.sources)


def test_mixed_dated_and_undated_rows_report_partial_coverage():
    brief = make_location_brief(TENANT, (_fact("semas", date(2026, 3, 1)), _fact("molit", None)))

    freshness = evaluate_location_freshness(brief.sources, today=date(2026, 10, 10))

    assert brief.data_as_of == date(2026, 3, 1)
    assert freshness.date_coverage == "partial"
    assert freshness.data_as_of == date(2026, 3, 1)


def test_scenario_inherits_sources_and_is_labelled_as_an_estimate():
    brief = make_location_brief(TENANT, (_fact("semas", date(2025, 6, 1)),))

    scenario = simulate_location_scenario(
        TENANT,
        brief,
        conversion_rate=0.1,
        average_ticket_krw=10_000,
        open_days=30,
        variable_cost_rate=0.4,
    )

    assert scenario.sources == brief.sources
    assert scenario.data_as_of == date(2025, 6, 1)
    assert scenario.estimate_basis == "assumption_estimate"


def test_freshness_is_current_until_the_threshold_and_stale_after_it():
    as_of = date(2025, 10, 10)
    sources = (LocationSourceRef("semas", as_of),)

    at_limit = evaluate_location_freshness(sources, today=date(2026, 10, 10))
    past_limit = evaluate_location_freshness(sources, today=date(2026, 10, 11))

    assert LOCATION_STALE_AFTER_DAYS == 365
    assert (at_limit.age_days, at_limit.stale, at_limit.date_coverage) == (365, False, "all")
    assert (past_limit.age_days, past_limit.stale) == (366, True)


def test_freshness_without_dates_is_unknown_not_current():
    freshness = evaluate_location_freshness(
        (LocationSourceRef("supplied", None),), today=date(2026, 10, 10)
    )

    assert freshness.data_as_of is None
    assert freshness.age_days is None
    assert freshness.stale is None
    assert freshness.date_coverage == "none"


def test_freshness_with_no_source_rows_is_unknown():
    freshness = evaluate_location_freshness((), today=date(2026, 10, 10))

    assert (freshness.data_as_of, freshness.stale, freshness.date_coverage) == (None, None, "none")


def test_freshness_rejects_an_observation_dated_after_today():
    with pytest.raises(InvalidValue):
        evaluate_location_freshness(
            (LocationSourceRef("semas", date(2026, 10, 11)),), today=date(2026, 10, 10)
        )
