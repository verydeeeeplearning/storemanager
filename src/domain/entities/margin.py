"""순마진·로스 구간·파킹통장 적립 엔티티 (PLAN_05B Phase 1·3 · SPEC §9.3).

결정적 계산 결과의 값 표현(LLM 추정 없음). 계산 규칙은 services/margin_calc.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class LossZone(StrEnum):
    """순마진 건전성 구간 — 로스 경보의 기준."""

    LOSS = "loss"  # 순마진 < 0 (판매가 < 원가)
    THIN = "thin"  # 0 ≤ 마진율 < 건전 임계 (얇은 마진, 경고)
    HEALTHY = "healthy"  # 마진율 ≥ 건전 임계


@dataclass(frozen=True)
class MenuMargin:
    """메뉴 1건의 직접원가 기준 상품 마진 계산 결과.

    ``net_margin_krw``는 기존 저장/API 호환 alias이며 영업이익·정산 금액이 아니다.
    """

    menu_id: str
    name: str
    unit_cost_krw: int
    sell_price_krw: int
    units_sold: int
    net_margin_krw: int
    margin_rate: float
    zone: LossZone

    @property
    def direct_cost_margin_krw(self) -> int:
        return self.net_margin_krw

    @property
    def metric_scope(self) -> str:
        return "sales_minus_direct_ingredient_cost"


@dataclass(frozen=True)
class MarginReport:
    """매장 전체 직접원가 기준 상품 마진 리포트 (읽기 전용 아티팩트)."""

    tenant_id: str
    lines: tuple[MenuMargin, ...]
    total_revenue_krw: int
    total_cost_krw: int
    total_net_margin_krw: int
    overall_margin_rate: float
    quality_score: float  # 입력 완성도 [0,1] — POS 부재/결측 시 강등
    generated_at: str

    @property
    def total_direct_cost_margin_krw(self) -> int:
        return self.total_net_margin_krw

    @property
    def metric_scope(self) -> str:
        return "sales_minus_direct_ingredient_cost"

    @property
    def loss_lines(self) -> tuple[MenuMargin, ...]:
        """로스(적자) 구간 메뉴만."""
        return tuple(line for line in self.lines if line.zone is LossZone.LOSS)

    @property
    def has_loss(self) -> bool:
        return bool(self.loss_lines)


@dataclass(frozen=True)
class ParkingReserve:
    """파킹통장 적립 가이드 — 결정적·면책(L1 표시). MON-01 ParkingReserve와 단일 산식."""

    base_krw: int
    rate: float
    suggested_krw: int
    disclaimer: str
