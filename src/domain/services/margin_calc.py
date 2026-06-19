"""순마진·로스 구간·파킹통장 적립 계산 규칙 — 결정적(LLM 없음) (PLAN_05B · SPEC §9.3).

도메인 순수: 외부 의존 0, now() 미사용(`generated_at` 주입). 마진율·로스 구간은 코드 룰로
결정되며 추정이 없다. 파킹통장 적립 산식은 MON-01 ParkingReserve와 단일 소스(중복 산출 금지).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from src.domain.entities.margin import (
    LossZone,
    MarginReport,
    MenuMargin,
    ParkingReserve,
)

# 건전 마진 임계 — 마진율이 이 미만이면 THIN(경고), 음수면 LOSS.
THIN_MARGIN_THRESHOLD = 0.15
# 파킹통장 적립 권장 비율(순마진 대비) — 면책 가이드 기본값.
DEFAULT_RESERVE_RATE = 0.10
_RATE_PRECISION = 6


def classify_zone(margin_rate: float, *, thin_threshold: float = THIN_MARGIN_THRESHOLD) -> LossZone:
    """마진율 → 로스 구간. 음수=LOSS, [0, 임계)=THIN, [임계, ∞)=HEALTHY."""
    if margin_rate < 0:
        return LossZone.LOSS
    if margin_rate < thin_threshold:
        return LossZone.THIN
    return LossZone.HEALTHY


def _margin_rate(unit_cost_krw: int, sell_price_krw: int) -> float:
    """단위 마진율 = (판매가-원가)/판매가. 판매가 0은 0/적자로 안전 처리."""
    if sell_price_krw > 0:
        return round((sell_price_krw - unit_cost_krw) / sell_price_krw, _RATE_PRECISION)
    return 0.0 if unit_cost_krw == 0 else -1.0


def compute_menu_margin(
    *,
    unit_cost_krw: int,
    sell_price_krw: int,
    units_sold: int,
    menu_id: str = "",
    name: str = "",
    thin_threshold: float = THIN_MARGIN_THRESHOLD,
) -> MenuMargin:
    """메뉴 1건의 순마진·마진율·로스 구간을 결정적으로 산출."""
    rate = _margin_rate(unit_cost_krw, sell_price_krw)
    net_margin = (sell_price_krw - unit_cost_krw) * units_sold
    return MenuMargin(
        menu_id=menu_id,
        name=name,
        unit_cost_krw=unit_cost_krw,
        sell_price_krw=sell_price_krw,
        units_sold=units_sold,
        net_margin_krw=net_margin,
        margin_rate=rate,
        zone=classify_zone(rate, thin_threshold=thin_threshold),
    )


def compute_margin_report(
    lines: Sequence[MenuMargin],
    *,
    tenant_id: str,
    generated_at: str,
    quality_score: float = 1.0,
) -> MarginReport:
    """메뉴별 마진을 합산한 매장 전체 리포트. overall_margin_rate는 매출 가중."""
    total_revenue = sum(line.sell_price_krw * line.units_sold for line in lines)
    total_cost = sum(line.unit_cost_krw * line.units_sold for line in lines)
    total_net = total_revenue - total_cost
    overall = round(total_net / total_revenue, _RATE_PRECISION) if total_revenue > 0 else 0.0
    return MarginReport(
        tenant_id=tenant_id,
        lines=tuple(lines),
        total_revenue_krw=total_revenue,
        total_cost_krw=total_cost,
        total_net_margin_krw=total_net,
        overall_margin_rate=overall,
        quality_score=quality_score,
        generated_at=generated_at,
    )


def input_quality_score(*, total_menus: int, menus_priced: int, sales_from_pos: bool) -> float:
    """입력 완성도 [0,1]. 원가/판매가 결측 비율 + POS 부재(USER-INPUT) 패널티."""
    if total_menus <= 0:
        return 0.0
    completeness = menus_priced / total_menus
    # POS 없이 USER-INPUT 판매량은 신뢰도 0.8배(품질 score로 표시, 동작은 유지).
    pos_factor = 1.0 if sales_from_pos else 0.8
    return round(completeness * pos_factor, _RATE_PRECISION)


def suggest_parking_reserve(
    net_margin_krw: int, *, rate: float = DEFAULT_RESERVE_RATE
) -> ParkingReserve:
    """순마진의 일정 비율을 적립 가이드로 제안(면책). 적자면 0 — 단일 산식(MON-01 정합)."""
    base = max(net_margin_krw, 0)
    return ParkingReserve(
        base_krw=base,
        rate=rate,
        suggested_krw=int(base * rate),
        disclaimer="적립 가이드는 참고용 추정이며 세무·재무 자문이 아닙니다 (면책).",
    )


def total_net_margin(lines: Iterable[MenuMargin]) -> int:
    """메뉴 마진 라인들의 순마진 합 — 적립/신호 입력용."""
    return sum(line.net_margin_krw for line in lines)
