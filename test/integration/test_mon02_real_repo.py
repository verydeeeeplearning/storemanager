"""MON-02 walking skeleton — 실 PostgresStateRepository(로컬 storeos-db)로 end-to-end.

fake(InMemoryStateRepository)가 아니라 실 어댑터 + RLS(GucTenantScope)로 동일 결과를 검증한다.
DB 미가용 시 pg fixtures가 graceful skip(PLAN_34 정책). PLAN_37 walking skeleton US-006.
"""

import pytest
from src.application.use_cases.compute_margin import compute_margin
from src.application.use_cases.ingest_sales import SaleLine, ingest_sales
from src.application.use_cases.register_recipe import register_menu_cost
from src.domain.entities.margin import LossZone
from src.domain.entities.recipe import MenuCost

from test.conftest import DB_TENANT_A

pytestmark = pytest.mark.integration

_AT = "2026-06-19T00:00:00Z"


def test_mon02_loop_on_real_postgres(pg_admin, pg_repo, scope_a):
    # tenant A 존재(menu_costs FK) — sales는 clean_db로 비어있음(시드 오염 없음).
    pg_admin.execute("INSERT INTO tenants(id, name) VALUES (%s, 'A')", (DB_TENANT_A,))

    register_menu_cost(
        menu_cost=MenuCost(menu_id="m1", name="김치찌개", unit_cost_krw=2200, sell_price_krw=8000),
        repo=pg_repo,
        scope=scope_a,
    )
    register_menu_cost(
        menu_cost=MenuCost(
            menu_id="m2", name="원가초과메뉴", unit_cost_krw=9000, sell_price_krw=8000
        ),
        repo=pg_repo,
        scope=scope_a,
    )
    ingest_sales(
        sales=[SaleLine(menu_id="m1", units_sold=10), SaleLine(menu_id="m2", units_sold=5)],
        repo=pg_repo,
        scope=scope_a,
        source="input",
    )

    report = compute_margin(repo=pg_repo, scope=scope_a, generated_at=_AT)

    # fake e2e(test_mon02)와 동일 결과 — 실 어댑터 경로로 재현.
    assert report.total_net_margin_krw == 53_000
    lines = {line.menu_id: line for line in report.lines}
    assert lines["m2"].zone is LossZone.LOSS
