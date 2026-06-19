"""MON-02 전체 운영 루프 — 입력→계산→경보→연계 신호 (PLAN_05B Phase 4 · SPEC §7.6).

결정적 capability: 외부 의존 0. 순마진 악화 시 telemetry로 연계 신호를 발행해 인텔리전스/성장
서브시스템의 입력이 된다("유기적 동작"의 첫 구체 구현, SPEC §7.6). 루프가 1개 capability에서 닫힘.
"""

import pytest
from src.application.use_cases.alert_loss import alert_loss
from src.application.use_cases.compute_margin import compute_margin
from src.application.use_cases.emit_margin_signal import emit_margin_signal
from src.application.use_cases.ingest_sales import SaleLine, ingest_sales
from src.application.use_cases.register_recipe import register_menu_cost
from src.domain.entities.margin import LossZone
from src.domain.entities.recipe import MenuCost
from src.domain.events.margin_signal import MarginSignalEvent

from test.fakes import FakeTenantScope, InMemoryStateRepository

pytestmark = [pytest.mark.e2e_loop]

_TENANT = "11111111-1111-1111-1111-111111111111"
_AT = "2026-06-19T00:00:00Z"


def test_mon02_full_loop_emits_linkage_signal():
    repo = InMemoryStateRepository()
    scope = FakeTenantScope(_TENANT)

    # Sense: 원가/판매가(USER-INPUT) + 판매량 입력.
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

    # Orient/Decide: 실시간 순마진 리포트(결정적).
    report = compute_margin(repo=repo, scope=scope, generated_at=_AT)
    assert report.total_net_margin_krw == 53_000
    lines = {line.menu_id: line for line in report.lines}
    assert lines["m2"].zone is LossZone.LOSS

    # Act: 로스 경보.
    alerts = alert_loss(report)
    assert [a.menu_id for a in alerts] == ["m2"]

    # Learn/연계: 순마진 악화 → telemetry 연계 신호 발행(인텔리전스/성장 입력, §7.6).
    signals: list[MarginSignalEvent] = []
    signal = emit_margin_signal(report, telemetry_sink=signals.append)
    assert signal is not None
    assert signals == [signal]  # 정확히 1건 발행
    assert signal.event == "margin.signal"
    assert signal.tenant_id == _TENANT
    assert signal.loss_menu_count == 1
    assert signal.severity == "critical"  # 적자 메뉴 존재


def test_healthy_margin_emits_no_signal():
    """건전 마진(악화 없음)이면 연계 신호를 발행하지 않는다 (노이즈 0)."""
    repo = InMemoryStateRepository()
    scope = FakeTenantScope(_TENANT)
    register_menu_cost(
        menu_cost=MenuCost(menu_id="m1", name="김치찌개", unit_cost_krw=2200, sell_price_krw=8000),
        repo=repo,
        scope=scope,
    )
    ingest_sales(
        sales=[SaleLine(menu_id="m1", units_sold=10)], repo=repo, scope=scope, source="input"
    )
    report = compute_margin(repo=repo, scope=scope, generated_at=_AT)

    signals: list[MarginSignalEvent] = []
    signal = emit_margin_signal(report, telemetry_sink=signals.append)
    assert signal is None
    assert signals == []
