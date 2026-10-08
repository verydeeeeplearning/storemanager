"""PLAN_70 Phase 3 D-03: `/tick` 이 테넌트마다 마감 점검을 부르고 결과를 보고서에 싣는다.

점검 자체의 규칙은 `test/unit/application/test_notify_deadline_sweep.py`(가짜 포트)와
`test/integration/test_grant_deadline_sweep_pg.py`(실제 PG)가 확인한다. 이 파일은 `/tick`
조립만 본다: 점검기를 주입받아 테넌트마다 한 번 부르는가, 한 테넌트의 실패가 나머지를 막지
않는가, run 구동(`run_tick`)이 실패해도 점검이 도는가, 점검기가 없으면 구성되지 않았다고
보고하는가.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from src.infrastructure.composition import build_tick_runtime
from src.infrastructure.runtime.tick import TickReport

TENANT_A = "11111111-1111-1111-1111-111111111111"
TENANT_B = "22222222-2222-2222-2222-222222222222"


@pytest.fixture
def two_tenants(monkeypatch: pytest.MonkeyPatch) -> None:
    import src.infrastructure.composition as composition

    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setattr(
        composition.config, "_list_tenant_ids", lambda _factory: [TENANT_A, TENANT_B]
    )


def _quiet_tick(monkeypatch: pytest.MonkeyPatch) -> None:
    import src.infrastructure.runtime.tick as tick_module

    monkeypatch.setattr(
        tick_module,
        "run_tick",
        lambda **_kwargs: TickReport(advanced=(), completed=(), dispatched=0),
    )


def _runner(**extra: object):
    runner = build_tick_runtime(
        app_factory=lambda: object(),
        admin_factory=lambda: object(),
        driver=lambda *_args: None,
        dispatcher=lambda ref: ref,
        **extra,  # type: ignore[arg-type]
    )
    assert runner is not None
    return runner


def _result(*, skipped: str | None, alerts: int = 0, deduplicated: int = 0) -> SimpleNamespace:
    return SimpleNamespace(
        skipped_reason=skipped, candidates=0, alerts=alerts, deduplicated=deduplicated
    )


def test_tick_calls_the_deadline_sweep_once_per_tenant_and_reports_the_totals(
    two_tenants: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _quiet_tick(monkeypatch)
    calls: list[str] = []

    class Worker:
        def sweep_tenant(self, tenant_id: str) -> SimpleNamespace:
            calls.append(tenant_id)
            if tenant_id == TENANT_A:
                return _result(skipped=None, alerts=3, deduplicated=1)
            return _result(skipped="already_swept")

    report = _runner(grant_deadline_worker=Worker())()

    assert sorted(calls) == [TENANT_A, TENANT_B]
    assert report["grant_deadline_configured"] is True
    assert report["grant_deadline_swept_tenants"] == 1
    assert report["grant_deadline_alerts"] == 3
    assert report["grant_deadline_alerts_deduplicated"] == 1
    assert report["grant_deadline_errors"] == []
    assert report["errors"] == []


def test_one_tenants_failure_is_recorded_and_does_not_stop_the_others(
    two_tenants: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _quiet_tick(monkeypatch)

    class Worker:
        def sweep_tenant(self, tenant_id: str) -> SimpleNamespace:
            if tenant_id == TENANT_A:
                raise RuntimeError("catalog unavailable")
            return _result(skipped=None, alerts=2)

    report = _runner(grant_deadline_worker=Worker())()

    assert report["grant_deadline_errors"] == [TENANT_A]
    assert report["grant_deadline_alerts"] == 2
    assert report["grant_deadline_swept_tenants"] == 1
    assert report["errors"] == [f"grant-deadline:{TENANT_A}"]


def test_the_deadline_sweep_does_not_depend_on_the_run_driver_succeeding(
    two_tenants: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    import src.infrastructure.runtime.tick as tick_module

    def _failing_tick(**_kwargs: object) -> TickReport:
        raise RuntimeError("run driver failed")

    monkeypatch.setattr(tick_module, "run_tick", _failing_tick)
    calls: list[str] = []

    class Worker:
        def sweep_tenant(self, tenant_id: str) -> SimpleNamespace:
            calls.append(tenant_id)
            return _result(skipped=None, alerts=1)

    report = _runner(grant_deadline_worker=Worker())()

    assert sorted(calls) == [TENANT_A, TENANT_B]
    assert report["grant_deadline_alerts"] == 2


def test_without_a_sweeper_the_report_says_the_sweep_is_not_configured(
    two_tenants: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _quiet_tick(monkeypatch)

    report = _runner()()

    assert report["grant_deadline_configured"] is False
    assert report["grant_deadline_swept_tenants"] == 0
    assert report["grant_deadline_alerts"] == 0
    assert report["grant_deadline_errors"] == []
