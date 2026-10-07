"""순마진 시험이 입력을 만들 때 쓰는 레시피·메뉴 원가 값 객체 (PLAN_05B · PLAN_70 Phase 2 C2).

제품 코드는 레시피 BOM 을 도메인 엔티티로 다루지 않는다. 마진 입력은 `api/finance.py` 가 SQL 행
(`menu_costs`)으로 받으므로 이 값 객체를 쓰는 `src/` 코드는 없다. 다만 `margin_calc` 의 순수 함수를
시험하는 파일이 원재료비(BOM 합)와 메뉴별 원가를 손으로 만들 때 쓰므로 시험 지원 코드로 옮겨 두었다.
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
