"""실시간 순마진 리포트(margin_calc+state_query), 로스 구간 경보, 파킹통장 적립.

PLAN: PLAN_05B Phase 3
수용 기준:
  - 실시간 순마진 리포트(원가·판매량 조회→계산), 로스 구간 경보
  - 파킹통장 적립액 리포트(결정적·면책), cross-tenant 격리
"""

import pytest
from src.application.use_cases.alert_loss import alert_loss
from src.application.use_cases.compute_margin import compute_margin
from src.application.use_cases.ingest_sales import SaleLine, ingest_sales
from src.application.use_cases.register_recipe import register_menu_cost
from src.application.use_cases.suggest_parking_reserve import suggest_parking_reserve
from src.domain.entities.margin import LossZone
from src.domain.entities.recipe import MenuCost

from test.fakes import FakeTenantScope, InMemoryStateRepository

pytestmark = [pytest.mark.integration]

_TENANT = "11111111-1111-1111-1111-111111111111"
_TENANT_B = "22222222-2222-2222-2222-222222222222"
_AT = "2026-06-19T00:00:00Z"


def _seed(repo, scope):
    """김치찌개(건전) + 원가초과메뉴(적자) + 판매량 입력."""
    register_menu_cost(
        menu_cost=MenuCost(menu_id="m1", name="김치찌개", unit_cost_krw=2200, sell_price_krw=8000),
        repo=repo,
        scope=scope,
    )
    register_menu_cost(
        menu_cost=MenuCost(
            menu_id="m2", name="원가초과메뉴", unit_cost_krw=9000, sell_price_krw=8000
        ),
        repo=repo,
        scope=scope,
    )
    ingest_sales(
        sales=[SaleLine(menu_id="m1", units_sold=10), SaleLine(menu_id="m2", units_sold=5)],
        repo=repo,
        scope=scope,
        source="input",
    )


def test_realtime_margin_report_aggregates():
    repo, scope = InMemoryStateRepository(), FakeTenantScope(_TENANT)
    _seed(repo, scope)
    report = compute_margin(repo=repo, scope=scope, generated_at=_AT)
    assert report.total_revenue_krw == 120_000  # 8000*10 + 8000*5
    assert report.total_cost_krw == 67_000  # 2200*10 + 9000*5
    assert report.total_net_margin_krw == 53_000
    lines = {line.menu_id: line for line in report.lines}
    assert lines["m1"].zone is LossZone.HEALTHY
    assert lines["m2"].zone is LossZone.LOSS
    assert report.has_loss is True
    assert report.generated_at == _AT


def test_loss_alert_only_for_loss_zone():
    repo, scope = InMemoryStateRepository(), FakeTenantScope(_TENANT)
    _seed(repo, scope)
    report = compute_margin(repo=repo, scope=scope, generated_at=_AT)
    alerts = alert_loss(report)
    assert [a.menu_id for a in alerts] == ["m2"]
    assert alerts[0].net_margin_krw == -5_000


def test_loss_alert_invokes_notify_sink():
    repo, scope = InMemoryStateRepository(), FakeTenantScope(_TENANT)
    _seed(repo, scope)
    report = compute_margin(repo=repo, scope=scope, generated_at=_AT)
    sent: list[str] = []
    alert_loss(report, notify=lambda a: sent.append(a.menu_id))
    assert sent == ["m2"]


def test_parking_reserve_deterministic_with_disclaimer():
    repo, scope = InMemoryStateRepository(), FakeTenantScope(_TENANT)
    _seed(repo, scope)
    report = compute_margin(repo=repo, scope=scope, generated_at=_AT)
    reserve = suggest_parking_reserve(report=report)
    assert reserve.base_krw == 53_000
    assert reserve.suggested_krw == 5_300  # 순마진의 10%
    assert "면책" in reserve.disclaimer


def test_cross_tenant_margin_isolation():
    repo = InMemoryStateRepository()
    scope_a, scope_b = FakeTenantScope(_TENANT), FakeTenantScope(_TENANT_B)
    _seed(repo, scope_a)
    # B 테넌트 스코프 리포트는 A의 원가/매출을 보지 못한다 (RLS 행위 명세).
    report_b = compute_margin(repo=repo, scope=scope_b, generated_at=_AT)
    assert report_b.lines == ()
    assert report_b.total_revenue_krw == 0
    assert report_b.has_loss is False
