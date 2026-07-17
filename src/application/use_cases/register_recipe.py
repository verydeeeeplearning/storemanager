"""레시피/메뉴 원가 USER-INPUT 등록 use case (PLAN_05B Phase 2 · SPEC §9.3).

레시피(BOM)는 재료 합으로 원재료비를 도출하고, 메뉴 원가는 직접 입력도 받는다.
`menu_costs` 엔티티에 테넌트 스코프로 적재(RLS 강제). 도메인·포트에만 의존(Clean Arch).
원가/판매가 결측(0)이면 `priced=False`로 표시해 품질 score 산출의 입력이 된다.
"""

from __future__ import annotations

from uuid import uuid4

from src.domain.entities.recipe import MenuCost, Recipe
from src.domain.interfaces.ports import Row, StateRepository, TenantScope


def _menu_row(
    *,
    menu_id: str,
    name: str,
    unit_cost_krw: int,
    sell_price_krw: int,
    tenant_id: str,
    basis_kind: str,
) -> Row:
    return {
        "id": str(uuid4()),
        "tenant_id": tenant_id,
        "menu_id": menu_id,
        "name": name,
        "unit_cost_krw": unit_cost_krw,
        "sell_price_krw": sell_price_krw,
        "priced": unit_cost_krw > 0 and sell_price_krw > 0,
        "basis_kind": basis_kind,
        "source": "user_input",
    }


def register_recipe(*, recipe: Recipe, repo: StateRepository, scope: TenantScope) -> Row:
    """레시피를 등록 — 원재료비는 BOM 합으로 결정적 도출."""
    row = _menu_row(
        menu_id=recipe.menu_id,
        name=recipe.name,
        unit_cost_krw=recipe.material_cost_krw,
        sell_price_krw=recipe.sell_price_krw,
        tenant_id=scope.tenant_id,
        basis_kind="recipe",
    )
    return repo.insert("menu_costs", row, scope)


def register_menu_cost(*, menu_cost: MenuCost, repo: StateRepository, scope: TenantScope) -> Row:
    """레시피 없이 메뉴별 원가/판매가를 직접 등록."""
    row = _menu_row(
        menu_id=menu_cost.menu_id,
        name=menu_cost.name,
        unit_cost_krw=menu_cost.unit_cost_krw,
        sell_price_krw=menu_cost.sell_price_krw,
        tenant_id=scope.tenant_id,
        basis_kind="menu_cost",
    )
    return repo.insert("menu_costs", row, scope)
