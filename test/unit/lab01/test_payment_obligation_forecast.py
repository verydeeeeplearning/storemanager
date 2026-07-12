"""선제 지급의무 예측 — 주 15h 경계 + 개근 게이트 (LAB-01 §9-4, PLAN_36).

주휴수당 지급의무는 주 소정 15h↑ ∧ 개근 시 발생. 경계(14.9/15.0/15.1h)와 결근 억제를 강제한다.
"""

from datetime import date, datetime

from src.domain.entities.payment_obligation import ObligationKind
from src.domain.entities.shift import Shift
from src.domain.services.payment_obligation import forecast_payment_obligations


def _shift(start: datetime, end: datetime) -> Shift:
    return Shift(shift_id="s", staff_id="staff-1", start_at=start, end_at=end)


def _forecast(shift: Shift, **kw):
    return forecast_payment_obligations(
        staff_id="staff-1", worked_shifts=[shift], threshold_hours=15.0, **kw
    )


def test_no_forecast_below_threshold():
    # 09:00-23:54 = 14.9h < 15h → 예측 없음
    out = _forecast(_shift(datetime(2026, 6, 22, 9, 0), datetime(2026, 6, 22, 23, 54)))
    assert out == ()


def test_forecast_at_threshold():
    # 09:00-익일 00:00 = 15.0h → 예측 1건
    out = _forecast(_shift(datetime(2026, 6, 22, 9, 0), datetime(2026, 6, 23, 0, 0)))
    assert len(out) == 1
    assert out[0].kind is ObligationKind.WEEKLY_HOLIDAY
    assert out[0].projected_hours == 15.0


def test_forecast_above_threshold():
    # 09:00-익일 00:06 = 15.1h → 예측 1건
    out = _forecast(_shift(datetime(2026, 6, 22, 9, 0), datetime(2026, 6, 23, 0, 6)))
    assert len(out) == 1
    assert out[0].projected_hours == 15.1


def test_absence_suppresses_forecast():
    shift = _shift(datetime(2026, 6, 22, 9, 0), datetime(2026, 6, 23, 0, 0))  # 15.0h
    iso = shift.start_at.isocalendar()
    out = _forecast(shift, absent_weeks=frozenset({(iso[0], iso[1])}))
    assert out == ()  # 결근 주는 개근 미충족 → 억제


def test_due_date_is_iso_week_end_and_lead_nonneg():
    shift = _shift(datetime(2026, 6, 22, 9, 0), datetime(2026, 6, 23, 0, 0))
    out = _forecast(shift)
    iso = shift.start_at.isocalendar()
    assert out[0].due_date == date.fromisocalendar(iso[0], iso[1], 7)
    assert out[0].lead_days >= 0
