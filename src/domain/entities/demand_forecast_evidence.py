"""Daily forecast periods and error against complete, dated observations."""

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from src.domain.errors import InvalidValue


@dataclass(frozen=True)
class ForecastPeriod:
    training_cutoff: date
    target_start: date
    days: int
    horizon: str

    def __post_init__(self) -> None:
        match = re.fullmatch(r"([1-9][0-9]*)([dw])", self.horizon)
        if (
            match is None
            or not 1 <= self.days <= 366
            or int(match[1]) * (7 if match[2] == "w" else 1) != self.days
        ):
            raise InvalidValue("horizon must describe the same 1..366 days as orderDays")
        if self.training_cutoff >= self.target_start:
            raise InvalidValue("training cutoff must precede the target period")

    @property
    def target_end(self) -> date:
        return self.target_start + timedelta(days=self.days - 1)

    def validate_dates(self, dates: tuple[date | None, ...]) -> Literal["all", "partial", "none"]:
        known = [day for day in dates if day is not None]
        if any(day > self.training_cutoff for day in known):
            raise InvalidValue("training sample is after the training cutoff")
        if len(set(known)) != len(known):
            raise InvalidValue("dated training evidence must contain one daily total per day")
        return "none" if not known else "all" if len(known) == len(dates) else "partial"


@dataclass(frozen=True)
class ForecastError:
    actual_units: int
    absolute_error_units: int
    relative_error: float | None


def evaluate_forecast(
    period: ForecastPeriod,
    predicted_units: int,
    actuals: tuple[tuple[date, int], ...],
    *,
    completed_on: date,
) -> ForecastError:
    if completed_on <= period.target_end:
        raise InvalidValue("forecast target period has not finished")
    days = {period.target_start + timedelta(days=i) for i in range(period.days)}
    if len(actuals) != period.days or {day for day, _ in actuals} != days:
        raise InvalidValue("actuals must contain exactly one total for each target day")
    if predicted_units < 0 or any(units < 0 for _, units in actuals):
        raise InvalidValue("forecast and actual quantities must be nonnegative")
    total = sum(units for _, units in actuals)
    absolute = abs(predicted_units - total)
    return ForecastError(total, absolute, absolute / total if total else None)
