from datetime import date

import pytest
from src.domain.entities.demand_forecast_evidence import ForecastPeriod, evaluate_forecast
from src.domain.errors import InvalidValue


def test_horizon_and_training_cutoff_describe_the_same_calculation():
    period = ForecastPeriod(date(2026, 10, 1), date(2026, 10, 2), 14, "2w")
    assert period.target_end == date(2026, 10, 15)
    assert period.validate_dates((date(2026, 9, 29), date(2026, 10, 1))) == "all"
    assert period.validate_dates((None, date(2026, 10, 1))) == "partial"
    assert period.validate_dates((None,)) == "none"


@pytest.mark.parametrize("days,horizon", [(2, "7d"), (7, "tomorrow"), (367, "367d")])
def test_conflicting_or_unbounded_horizons_are_not_silently_stored(days, horizon):
    with pytest.raises(InvalidValue):
        ForecastPeriod(date(2026, 10, 1), date(2026, 10, 2), days, horizon)


def test_future_or_repeated_daily_samples_are_not_training_evidence():
    period = ForecastPeriod(date(2026, 10, 1), date(2026, 10, 2), 2, "2d")
    with pytest.raises(InvalidValue, match="cutoff"):
        period.validate_dates((date(2026, 10, 2),))
    with pytest.raises(InvalidValue, match="one daily"):
        period.validate_dates((date(2026, 10, 1), date(2026, 10, 1)))


def test_actuals_cover_each_target_day_and_do_not_count_duplicates():
    period = ForecastPeriod(date(2026, 10, 1), date(2026, 10, 2), 2, "2d")
    for actuals in (((date(2026, 10, 2), 5),), ((date(2026, 10, 2), 5), (date(2026, 10, 2), 5))):
        with pytest.raises(InvalidValue, match="target day"):
            evaluate_forecast(period, 20, actuals, completed_on=date(2026, 10, 4))


def test_error_uses_period_totals_and_never_input_quality():
    period = ForecastPeriod(date(2026, 10, 1), date(2026, 10, 2), 2, "2d")
    actuals = ((date(2026, 10, 2), 4), (date(2026, 10, 3), 6))
    error = evaluate_forecast(period, 20, actuals, completed_on=date(2026, 10, 4))
    assert error.actual_units == 10
    assert error.absolute_error_units == 10
    assert error.relative_error == 1.0
    with pytest.raises(InvalidValue, match="finished"):
        evaluate_forecast(period, 20, actuals, completed_on=date(2026, 10, 3))


def test_zero_actuals_keep_undefined_relative_error_unknown():
    period = ForecastPeriod(date(2026, 10, 1), date(2026, 10, 2), 1, "1d")
    error = evaluate_forecast(period, 4, ((date(2026, 10, 2), 0),), completed_on=date(2026, 10, 3))
    assert error.absolute_error_units == 4
    assert error.relative_error is None
