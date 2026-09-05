from __future__ import annotations

from types import SimpleNamespace

import pytest
from src.infrastructure.composition import build_tick_runtime
from src.infrastructure.kernel.approval_expiry import ApprovalExpiryReport

TENANT_A = "11111111-1111-1111-1111-111111111111"
TENANT_B = "22222222-2222-2222-2222-222222222222"


def test_tick_reports_bounded_hitl_expiry_and_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import src.infrastructure.composition as composition
    import src.infrastructure.runtime.tick as tick_module

    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setattr(
        composition.config, "_list_tenant_ids", lambda _factory: [TENANT_A, TENANT_B]
    )
    monkeypatch.setattr(
        tick_module,
        "run_tick",
        lambda **_kwargs: SimpleNamespace(
            advanced=(),
            completed=(),
            dispatched=0,
            quota_denied=(),
            claimed=(),
            driven=(),
            lease_lost=(),
            deadline_exhausted=False,
        ),
    )

    class Sweeper:
        def sweep(self, tenant_id: str) -> ApprovalExpiryReport:
            if tenant_id == TENANT_A:
                raise RuntimeError("database unavailable")
            return ApprovalExpiryReport(
                timed_out_runs=2,
                invalid_policy_runs=1,
                backlog_may_remain=True,
            )

    runner = build_tick_runtime(
        app_factory=lambda: object(),
        admin_factory=lambda: object(),
        driver=lambda *_args: None,
        dispatcher=lambda ref: ref,
        approval_sweeper=Sweeper(),
    )

    assert runner is not None
    report = runner()
    assert report["hitl_expiry_configured"] is True
    assert report["hitl_approvals_timed_out"] == 2
    assert report["hitl_expiry_invalid_policy_runs"] == 1
    assert report["hitl_expiry_errors"] == [TENANT_A]
    assert report["hitl_expiry_backlog_tenants"] == [TENANT_B]
    assert report["errors"] == [f"hitl-expiry:{TENANT_A}"]
