from collections.abc import Sequence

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
