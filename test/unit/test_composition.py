import pytest
from src.infrastructure.composition import build_readiness_probe


@pytest.fixture
def _clear_dsn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("STOREOS_APP_DSN", raising=False)


def test_probe_empty_when_no_state_db_configured(_clear_dsn: None):
    probe = build_readiness_probe(reachable=lambda _dsn: True)

    assert list(probe()) == []


def test_probe_reports_state_db_healthy_when_reachable(
    _clear_dsn: None, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("DATABASE_URL", "postgresql://x/y")
    probe = build_readiness_probe(reachable=lambda _dsn: True)

    deps = list(probe())

    assert len(deps) == 1
    assert deps[0].name == "state_db"
    assert deps[0].healthy is True


def test_probe_reports_state_db_unhealthy_when_unreachable(
    _clear_dsn: None, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("DATABASE_URL", "postgresql://x/y")
    probe = build_readiness_probe(reachable=lambda _dsn: False)

    deps = list(probe())

    assert deps[0].name == "state_db"
    assert deps[0].healthy is False
