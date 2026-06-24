import pytest
from src.infrastructure.deploy.contracts import DependencyStatus, healthz, readyz


@pytest.mark.readiness
def test_liveness_skips_dependency_check():
    result = healthz()

    assert result.status_code == 200
    assert result.status == "ok"
    assert result.checked_dependencies == ()


@pytest.mark.readiness
def test_readiness_reflects_dependencies():
    healthy = readyz(
        [
            DependencyStatus("supabase", True),
            DependencyStatus("checkpointer", True),
            DependencyStatus("model_gateway", True),
        ]
    )
    broken = readyz(
        [
            DependencyStatus("supabase", True),
            DependencyStatus("checkpointer", False),
            DependencyStatus("model_gateway", True),
        ]
    )
    draining = readyz([DependencyStatus("supabase", True)], accepting_traffic=False)

    assert healthy.status_code == 200
    assert broken.status_code == 503
    assert broken.failed_dependencies == ("checkpointer",)
    assert draining.status_code == 503
    assert "draining" in draining.failed_dependencies
