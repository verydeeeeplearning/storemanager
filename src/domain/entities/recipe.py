"""레시피·메뉴 원가 엔티티 — 순마진 계산의 USER-INPUT 원천 (PLAN_05B Phase 1 · SPEC §9.3).

도메인 순수: 외부 의존 0. 원가는 BOM(레시피) 또는 메뉴별 직접 입력으로 들어온다.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Ingredient:
    """레시피 구성 재료 — 단위 원가 × 소요량."""

    name: str
    unit_cost_krw: int
    quantity: float = 1.0


@dataclass(frozen=True)
class Recipe:
    """메뉴 레시피(BOM) — 재료 합으로 원재료비를 결정적으로 산출."""

    menu_id: str
    name: str
    sell_price_krw: int
    ingredients: tuple[Ingredient, ...] = ()

    @property
    def material_cost_krw(self) -> int:
        """재료별 (단위원가 × 소요량) 합 = 메뉴 원재료비."""
        return round(sum(i.unit_cost_krw * i.quantity for i in self.ingredients))


@dataclass(frozen=True)
class MenuCost:
    """레시피 없이 메뉴별 원가/판매가를 직접 입력하는 경우의 원천."""

    menu_id: str
    name: str
    unit_cost_krw: int
    sell_price_krw: int
