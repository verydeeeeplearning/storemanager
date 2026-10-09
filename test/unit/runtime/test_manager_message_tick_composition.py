"""PLAN68 K04: the tick drives due manager messages before and after outer runs."""

from __future__ import annotations

from typing import Any

import pytest
import src.infrastructure.composition as composition
import src.infrastructure.composition.runtime as runtime_module
import src.infrastructure.runtime.tick as tick_module
from src.application.use_cases.run_manager_messages import ManagerMessagePassReport
from src.infrastructure.composition import build_tick_runtime
from src.infrastructure.composition.runtime import ManagerMessageRuntime
from src.infrastructure.runtime.tick import TickReport

TENANT_A = "11111111-1111-1111-1111-111111111111"
TENANT_B = "22222222-2222-2222-2222-222222222222"


@pytest.fixture
def call_order(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    order: list[str] = []
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.delenv("MANAGER_RUN_ADMISSION", raising=False)
    monkeypatch.setattr(
        composition.config, "_list_tenant_ids", lambda _factory: [TENANT_A, TENANT_B]
    )
    # The fairness rotation depends on wall-clock minutes; pin the tenant order.
    monkeypatch.setattr(
        runtime_module, "rotate_tenants_for_fairness", lambda tenant_ids, **_: list(tenant_ids)
    )

    def run_tick(*, scope: Any, **_kwargs: object) -> TickReport:
        order.append(f"tick:{scope.tenant_id}")
        return TickReport(advanced=(), completed=(), dispatched=0)

    monkeypatch.setattr(tick_module, "run_tick", run_tick)
    return order


def unused(*_args: object) -> None:
    raise AssertionError("an injected driver must not reach the manager consumers")


def fake_manager_runtime(order: list[str]) -> ManagerMessageRuntime:
    def run_pass(tenant_id: str) -> ManagerMessagePassReport:
        order.append(f"pass:{tenant_id}")
        if tenant_id == TENANT_B:
            raise RuntimeError("private provider text")
        return ManagerMessagePassReport((("m-1", "interpretation_requested"),), (("m-2", "X"),))

    return ManagerMessageRuntime(
        staged_admission=frozenset({"mgr01"}),
        intake_for=unused,
        plan_for=unused,
        run_pass=run_pass,
    )


def build(manager: ManagerMessageRuntime | None, **changes: Any) -> dict[str, object]:
    values: dict[str, Any] = dict(
        app_factory=lambda: object(),
        admin_factory=lambda: object(),
        driver=lambda *_args: None,
        dispatcher=lambda ref: ref,
        manager_messages=manager,
    )
    values.update(changes)
    runner = build_tick_runtime(**values)
    assert runner is not None
    return runner()


def test_pass_runs_around_the_outer_tick_and_reports_without_exception_text(call_order):
    report = build(fake_manager_runtime(call_order))
    assert call_order == [
        f"pass:{TENANT_A}",
        f"tick:{TENANT_A}",
        f"pass:{TENANT_A}",
        f"pass:{TENANT_B}",
        f"tick:{TENANT_B}",
        f"pass:{TENANT_B}",
    ]
    assert report["manager_messages_configured"] is True
    assert [TENANT_A, "m-1", "interpretation_requested"] in report["manager_message_outcomes"]
    assert [TENANT_A, "m-2", "X"] in report["manager_message_errors"]
    assert [TENANT_B, "", "RuntimeError"] in report["manager_message_errors"]
    assert "private provider text" not in repr(report)
    # One marker per tenant even though both passes of each tenant reported errors.
    assert report["errors"].count(f"manager-messages:{TENANT_A}") == 1
    assert report["errors"].count(f"manager-messages:{TENANT_B}") == 1


def test_without_a_manager_runtime_the_tick_is_unchanged(call_order):
    report = build(None)
    assert report["manager_messages_configured"] is False
    assert all(not item.startswith("pass:") for item in call_order)


def test_tick_reuses_the_injected_actual_runtime_tracer(call_order, monkeypatch):
    tracer = runtime_module.build_active_runtime_tracer(lambda: object())

    def duplicate(*args, **kwargs):
        raise AssertionError("tick assembled a second tracer")

    monkeypatch.setattr(runtime_module, "build_active_runtime_tracer", duplicate)
    report = build(None, runtime_tracer=tracer)
    assert report["driver_kind"] == "injected"


def test_production_tick_refuses_to_start_with_dev_admission(call_order, monkeypatch):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("MANAGER_RUN_ADMISSION", "dev")
    with pytest.raises(RuntimeError, match="forbidden in production"):
        build(None, driver=None)
