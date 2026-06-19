"""파킹통장 적립 가이드 use case (PLAN_05B Phase 3 · SPEC §9.3, 회의 D7).

순마진 리포트 → 적립 권장액(결정적·면책, L1 표시). 적립 산식은 도메인 단일 소스를 재사용해
MON-01 ParkingReserve와 중복 산출하지 않는다. 외부 의존·side-effect 없음.
"""

from __future__ import annotations

from src.domain.entities.margin import MarginReport, ParkingReserve
from src.domain.services.margin_calc import DEFAULT_RESERVE_RATE
from src.domain.services.margin_calc import suggest_parking_reserve as _reserve_formula


def suggest_parking_reserve(
    *, report: MarginReport, rate: float = DEFAULT_RESERVE_RATE
) -> ParkingReserve:
    """리포트의 총 순마진을 기준으로 적립 가이드를 산출(면책 문구 포함)."""
    return _reserve_formula(report.total_net_margin_krw, rate=rate)
