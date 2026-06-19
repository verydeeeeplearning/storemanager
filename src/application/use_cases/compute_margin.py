"""실시간 순마진 리포트 use case (PLAN_05B Phase 3 · SPEC §9.3).

`menu_costs`(원가/판매가)와 `sales`(판매량)를 테넌트 스코프로 조회(state_query)해 메뉴별 마진을
계산하고 매장 전체 리포트를 산출한다. 결정적 — margin_calc 도메인 서비스에만 의존(LLM 없음).
RLS는 StateRepository+TenantScope가 강제하므로 cross-tenant 누출 0.
"""

from __future__ import annotations

from src.domain.entities.margin import MarginReport
from src.domain.interfaces.ports import StateRepository, TenantScope
from src.domain.services.margin_calc import (
    THIN_MARGIN_THRESHOLD,
    compute_margin_report,
    compute_menu_margin,
    input_quality_score,
)


def compute_margin(
    *,
    repo: StateRepository,
    scope: TenantScope,
    generated_at: str,
    sales_from_pos: bool = False,
    thin_threshold: float = THIN_MARGIN_THRESHOLD,
) -> MarginReport:
    """등록된 메뉴 원가 + 판매량을 합쳐 실시간 순마진 리포트를 만든다."""
    menus = repo.query("menu_costs", {}, scope)
    sales = repo.query("sales", {}, scope)

    units_by_menu: dict[str, int] = {}
    for sale in sales:
        menu_id = sale["menu_id"]
        units_by_menu[menu_id] = units_by_menu.get(menu_id, 0) + int(sale["units_sold"])

    lines = [
        compute_menu_margin(
            menu_id=menu["menu_id"],
            name=menu["name"],
            unit_cost_krw=int(menu["unit_cost_krw"]),
            sell_price_krw=int(menu["sell_price_krw"]),
            units_sold=units_by_menu.get(menu["menu_id"], 0),
            thin_threshold=thin_threshold,
        )
        for menu in menus
    ]
    priced = sum(1 for menu in menus if menu.get("priced"))
    quality = input_quality_score(
        total_menus=len(menus), menus_priced=priced, sales_from_pos=sales_from_pos
    )
    return compute_margin_report(
        lines, tenant_id=scope.tenant_id, generated_at=generated_at, quality_score=quality
    )
