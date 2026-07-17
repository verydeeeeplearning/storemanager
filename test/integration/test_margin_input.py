"""레시피/원가 USER-INPUT 등록, 판매량 POS(Phase 2)/입력, 결측 시 품질 score.

PLAN: PLAN_05B Phase 2
수용 기준:
  - 레시피/원가 USER-INPUT 등록(BOM 원가 도출·직접 입력), 판매량 입력(POS는 Phase 2)
  - 원가 결측 시 품질 score 강등 표시, cross-tenant 격리
"""

import pytest
from src.application.use_cases.ingest_sales import (
    SaleLine,
    assess_input_quality,
    ingest_sales,
)
from src.application.use_cases.register_recipe import register_menu_cost, register_recipe
from src.domain.entities.recipe import Ingredient, MenuCost, Recipe

from test.fakes import FakeTenantScope, InMemoryStateRepository

pytestmark = [pytest.mark.integration]

_TENANT = "11111111-1111-1111-1111-111111111111"
_TENANT_B = "22222222-2222-2222-2222-222222222222"


def _repo_scope():
    return InMemoryStateRepository(), FakeTenantScope(_TENANT)


def test_register_recipe_derives_cost_from_bom():
    repo, scope = _repo_scope()
    row = register_recipe(
        recipe=Recipe(
            menu_id="m1",
            name="김치찌개",
            sell_price_krw=8000,
            ingredients=(
                Ingredient(name="돼지고기", unit_cost_krw=1200, quantity=1.0),
                Ingredient(name="김치", unit_cost_krw=500, quantity=2.0),
            ),
        ),
        repo=repo,
        scope=scope,
    )
    assert row["unit_cost_krw"] == 2200  # BOM 합
    assert row["sell_price_krw"] == 8000
    assert row["tenant_id"] == _TENANT
    assert row["priced"] is True
    assert row["basis_kind"] == "recipe"
    assert row["source"] == "user_input"


def test_register_menu_cost_direct_input():
    repo, scope = _repo_scope()
    row = register_menu_cost(
        menu_cost=MenuCost(menu_id="m2", name="라면", unit_cost_krw=1000, sell_price_krw=4000),
        repo=repo,
        scope=scope,
    )
    assert row["unit_cost_krw"] == 1000
    assert row["sell_price_krw"] == 4000
    assert row["priced"] is True
    assert row["basis_kind"] == "menu_cost"


def test_ingest_sales_input_source_marked_non_pos():
    repo, scope = _repo_scope()
    report = ingest_sales(
        sales=[SaleLine(menu_id="m1", units_sold=10), SaleLine(menu_id="m2", units_sold=5)],
        repo=repo,
        scope=scope,
        source="input",
    )
    assert report.inserted == 2
    assert report.sales_from_pos is False  # POS는 Phase 2 — USER-INPUT


def test_missing_cost_lowers_quality_score():
    repo, scope = _repo_scope()
    # m1: 가격 완비, m3: 원가/판매가 미정(결측).
    register_recipe(
        recipe=Recipe(
            menu_id="m1",
            name="김치찌개",
            sell_price_krw=8000,
            ingredients=(Ingredient(name="김치", unit_cost_krw=2200, quantity=1.0),),
        ),
        repo=repo,
        scope=scope,
    )
    register_menu_cost(
        menu_cost=MenuCost(menu_id="m3", name="신메뉴(미정)", unit_cost_krw=0, sell_price_krw=0),
        repo=repo,
        scope=scope,
    )
    score = assess_input_quality(repo=repo, scope=scope, sales_from_pos=False)
    assert score == pytest.approx(0.4)  # priced 1/2 × POS부재 0.8


def test_cross_tenant_menu_cost_isolation():
    repo = InMemoryStateRepository()
    scope_a, scope_b = FakeTenantScope(_TENANT), FakeTenantScope(_TENANT_B)
    register_menu_cost(
        menu_cost=MenuCost(menu_id="m1", name="A메뉴", unit_cost_krw=1000, sell_price_krw=4000),
        repo=repo,
        scope=scope_a,
    )
    # B 테넌트 스코프로는 A의 원가가 보이지 않는다 (RLS 행위 명세).
    assert repo.query("menu_costs", {}, scope_b) == []
    assert len(repo.query("menu_costs", {}, scope_a)) == 1
