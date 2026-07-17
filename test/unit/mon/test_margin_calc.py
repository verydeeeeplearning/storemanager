"""원가·판매가·판매량 → 순마진·마진율·로스 구간 (결정적, LLM 없음).

PLAN: PLAN_05B Phase 1 · SPEC §9.3
수용 기준:
  - 원가·판매가·판매량 → 순마진·마진율·로스 구간
  - 경계값(원가>판매가·breakeven·판매가 0 등) 케이스, 결정적
"""

import pytest
from src.domain.entities.margin import LossZone
from src.domain.entities.recipe import Ingredient, MenuCost, Recipe
from src.domain.services.margin_calc import classify_zone, compute_menu_margin


def test_recipe_material_cost_from_bom():
    """레시피 BOM(재료×수량) 합 = 원재료비 (결정적)."""
    recipe = Recipe(
        menu_id="m1",
        name="김치찌개",
        sell_price_krw=8000,
        ingredients=(
            Ingredient(name="돼지고기", unit_cost_krw=1200, quantity=1.0),
            Ingredient(name="김치", unit_cost_krw=500, quantity=2.0),
        ),
    )
    assert recipe.material_cost_krw == 2200  # 1200*1 + 500*2


def test_compute_menu_margin_healthy():
    """판매가>원가 충분 → HEALTHY, 순마진=마진×판매량."""
    m = compute_menu_margin(unit_cost_krw=2200, sell_price_krw=8000, units_sold=10)
    assert m.net_margin_krw == 58000  # (8000-2200)*10
    assert m.direct_cost_margin_krw == 58000
    assert m.metric_scope == "sales_minus_direct_ingredient_cost"
    assert m.margin_rate == pytest.approx(0.725)  # 5800/8000
    assert m.zone is LossZone.HEALTHY


def test_compute_menu_margin_loss_when_cost_exceeds_price():
    """원가>판매가 → 음수 순마진 + LOSS 구간 (경계: 페인 직격)."""
    m = compute_menu_margin(unit_cost_krw=9000, sell_price_krw=8000, units_sold=5)
    assert m.net_margin_krw == -5000  # (8000-9000)*5
    assert m.margin_rate < 0
    assert m.zone is LossZone.LOSS


def test_classify_zone_boundaries():
    """구간 경계값: 음수=LOSS, breakeven/임계미만=THIN, 임계이상=HEALTHY."""
    assert classify_zone(-0.01) is LossZone.LOSS
    assert classify_zone(0.0) is LossZone.THIN  # breakeven
    assert classify_zone(0.10) is LossZone.THIN  # 건전 임계(0.15) 미만
    assert classify_zone(0.15) is LossZone.HEALTHY  # 임계 도달
    assert classify_zone(0.30) is LossZone.HEALTHY


def test_menu_cost_direct_input_without_recipe():
    """레시피 없이 메뉴별 원가/판매가 직접 입력으로도 계산."""
    mc = MenuCost(menu_id="m2", name="라면", unit_cost_krw=1000, sell_price_krw=4000)
    m = compute_menu_margin(
        unit_cost_krw=mc.unit_cost_krw, sell_price_krw=mc.sell_price_krw, units_sold=3
    )
    assert m.net_margin_krw == 9000  # (4000-1000)*3
    assert m.zone is LossZone.HEALTHY


def test_zero_price_is_loss_not_crash():
    """판매가 0(입력 오류) → division-by-zero 없이 LOSS로 안전 분류."""
    m = compute_menu_margin(unit_cost_krw=500, sell_price_krw=0, units_sold=2)
    assert m.zone is LossZone.LOSS
    assert m.net_margin_krw == -1000  # (0-500)*2
