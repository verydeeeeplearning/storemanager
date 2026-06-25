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
