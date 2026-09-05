from __future__ import annotations

from types import SimpleNamespace

import pytest
from src.infrastructure.composition import build_tick_runtime

TENANT_A = "11111111-1111-1111-1111-111111111111"
TENANT_B = "22222222-2222-2222-2222-222222222222"


def test_tick_reports_trusted_incident_signal_projection_and_failure(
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

    class Worker:
        def ingest_tenant(self, tenant_id: str) -> SimpleNamespace:
            if tenant_id == TENANT_A:
                raise RuntimeError("source unavailable")
            return SimpleNamespace(scanned=4, created=1, deduplicated=2, observed=1)

    runner = build_tick_runtime(
        app_factory=lambda: object(),
        admin_factory=lambda: object(),
        driver=lambda *_args: None,
        dispatcher=lambda ref: ref,
        incident_signal_worker=Worker(),
    )

    assert runner is not None
    report = runner()
    assert report["incident_signal_worker_configured"] is True
    assert report["incident_signals_scanned"] == 4
    assert report["incidents_created"] == 1
    assert report["incident_signals_deduplicated"] == 2
    assert report["incident_signal_observations"] == 1
    assert report["incident_signal_errors"] == [TENANT_A]
    assert report["errors"] == [f"incident-signals:{TENANT_A}"]
