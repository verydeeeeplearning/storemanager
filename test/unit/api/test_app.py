from collections.abc import Sequence

import src.infrastructure.api.main as api_main
from fastapi.testclient import TestClient
from src.infrastructure.api.main import create_app
from src.infrastructure.deploy.contracts import DependencyStatus


def test_healthz_is_liveness_only():
    client = TestClient(create_app())

    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["checked"] == []


def test_readyz_ready_when_no_failed_dependencies():
    client = TestClient(create_app(readiness_probe=lambda: []))

    response = client.get("/readyz")

    assert response.status_code == 200
    assert response.json()["status"] == "ready"


def test_readyz_503_when_dependency_unhealthy():
    def probe() -> Sequence[DependencyStatus]:
        return [
            DependencyStatus("supabase", True),
            DependencyStatus("checkpointer", False),
        ]

    client = TestClient(create_app(readiness_probe=probe))

    response = client.get("/readyz")

    assert response.status_code == 503
    assert "checkpointer" in response.json()["failed"]


def test_tick_runs_when_runner_configured():
    report = {"tenants": 1, "advanced": ["r1"], "completed": ["r1"], "dispatched": 0}
    client = TestClient(create_app(readiness_probe=lambda: [], tick_runner=lambda: report))

    response = client.post("/tick")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["completed"] == ["r1"]


def test_tick_500_when_runner_reports_errors():
    report = {
        "tenants": 2,
        "advanced": [],
        "completed": [],
        "dispatched": 0,
        "errors": ["tenant-a"],
    }
    client = TestClient(create_app(readiness_probe=lambda: [], tick_runner=lambda: report))

    response = client.post("/tick")

    assert response.status_code == 500
    assert response.json()["status"] == "tick_errors"
    assert response.json()["errors"] == ["tenant-a"]


def test_tick_503_when_draining():
    """SIGTERM drain 중에는 새 tick claim 거부(graceful drain, PLAN_34 §3.5)."""
    client = TestClient(
        create_app(readiness_probe=lambda: [], tick_runner=lambda: {"advanced": []})
    )
    client.app.state.accepting_traffic = False

    response = client.post("/tick")

    assert response.status_code == 503
    assert response.json()["status"] == "draining"


def test_tick_503_when_not_configured(monkeypatch):
    """tick_runner 미설정(DB 없음)이면 503 not_configured."""
    monkeypatch.setattr(api_main, "build_tick_runtime", lambda: None)
    client = TestClient(create_app(readiness_probe=lambda: []))

    response = client.post("/tick")

    assert response.status_code == 503
    assert response.json()["status"] == "tick_not_configured"


def test_drain_flushes_and_shuts_down_traces():
    """SIGTERM drain = accepting_traffic=False + trace span drain (PLAN_38 otel-flush)."""
    calls = {"flush": 0, "shutdown": 0}

    class _SpyExporter:
        def force_flush(self, timeout_millis: int = 5000) -> bool:
            calls["flush"] += 1
            return True

        def shutdown(self) -> None:
            calls["shutdown"] += 1

    app = create_app(
        readiness_probe=lambda: [], tick_runner=lambda: {}, trace_exporter=_SpyExporter()
    )
    app.state._drain()  # SIGTERM 콜백 직접 호출

    assert app.state.accepting_traffic is False
    assert calls["flush"] == 1  # span 버퍼 drain
    assert calls["shutdown"] == 1


def test_drain_is_exception_safe(monkeypatch):
    """trace exporter flush가 실패해도 drain은 종료를 막지 않는다."""
    class _BoomExporter:
        def force_flush(self, timeout_millis: int = 5000) -> bool:
            raise RuntimeError("flush down")

        def shutdown(self) -> None:
            raise RuntimeError("shutdown down")

    app = create_app(
        readiness_probe=lambda: [], tick_runner=lambda: {}, trace_exporter=_BoomExporter()
    )
    app.state._drain()  # 예외가 전파되면 안 됨
    assert app.state.accepting_traffic is False
