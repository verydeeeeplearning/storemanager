"""스케줄 입력 수집 + 결측 degrade (가용시간·가중치/선호·수요·피크·매장규칙).

PLAN: PLAN_05 Phase 2 · SPEC §8.2 · §14.2
수용 기준:
  - 가용시간(USER-INPUT)·직원별 가중치/선호·피크(POS/입력)·매장규칙(OKF) 수집
  - 결측 시 degrade(크래시 없이 missing/quality_score 강등)
"""

from datetime import datetime

import pytest
from src.application.use_cases.collect_scheduling_input import collect_scheduling_input
from src.domain.entities.shift import (
    Availability,
    StaffingDemand,
    StaffPreference,
    TimeWindow,
)

pytestmark = [pytest.mark.integration]


def _win(day: int, start_h: int, end_h: int) -> TimeWindow:
    return TimeWindow(
        start_at=datetime(2026, 6, day, start_h, 0),
        end_at=datetime(2026, 6, day, end_h, 0),
    )


def _full_kwargs() -> dict:
    return dict(
        availabilities=[Availability("s1", (_win(15, 9, 18),))],
        preferences=[StaffPreference("s1", weight=1.5, preferred=(_win(15, 9, 13),))],
        demands=[StaffingDemand(_win(15, 9, 18), required_headcount=1)],
        peak_from_pos=True,
        store_rules_loaded=True,
    )


def test_full_input_high_quality_no_missing():
    """모든 소스 완비 + POS 피크 → quality 1.0, 결측 0, 강등 아님."""
    result = collect_scheduling_input(**_full_kwargs())
    assert result.missing == ()
    assert result.quality_score == pytest.approx(1.0)
    assert result.is_degraded is False
    assert result.preferences[0].weight == 1.5  # 가중치 보존(동적조정 입력)


def test_missing_availability_degrades_not_crash():
    """가용시간 결측 → missing에 'availability' 누적, quality 강등, 크래시 없음."""
    kwargs = _full_kwargs()
    kwargs["availabilities"] = []
    result = collect_scheduling_input(**kwargs)
    assert "availability" in result.missing
    assert result.quality_score < 1.0
    assert result.is_degraded is True


def test_no_pos_peak_falls_back_to_user_input():
    """POS 피크 부재 → peak_from_pos False, USER-INPUT 대체(강등 표시)지만 계속 동작."""
    kwargs = _full_kwargs()
    kwargs["peak_from_pos"] = False
    result = collect_scheduling_input(**kwargs)
    assert result.peak_from_pos is False
    assert "pos_peak" in result.missing
    assert result.quality_score == pytest.approx(0.8)  # 필수 3/3 × POS부재 0.8


def test_empty_input_lowest_quality():
    """전 소스 결측 → 필수 전부 missing, quality 0, 강등(추정 없이 표시만)."""
    result = collect_scheduling_input()
    assert set(result.missing) >= {"availability", "demand", "store_rules", "pos_peak"}
    assert result.quality_score == pytest.approx(0.0)
    assert result.is_degraded is True
