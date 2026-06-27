import logging
import sys

import pytest
from src.infrastructure.composition import _postgres_reachable, build_readiness_probe


def test_postgres_reachable_logs_warning_on_connect_failure(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
):
    """connect 실패 시 무로그 흡수 금지 — WARNING 1건, dsn 비번 미노출 (PLAN_38 pg-reachable)."""
    import psycopg

    def _boom(*_a: object, **_k: object) -> object:
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr(psycopg, "connect", _boom)
    with caplog.at_level(logging.WARNING):
        result = _postgres_reachable("postgresql://user:SECRETPW@badhost:5432/db")

    assert result is False
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) >= 1
    combined = " ".join(r.getMessage() for r in warnings)
    assert "SECRETPW" not in combined  # 비번/원문 dsn 미노출


def test_postgres_reachable_logs_on_import_error(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
):
    """psycopg 미설치(ImportError) 분기도 구분되는 WARNING 후 False (PLAN_38 pg-reachable)."""
    monkeypatch.setitem(sys.modules, "psycopg", None)  # import psycopg -> ImportError
    with caplog.at_level(logging.WARNING):
        result = _postgres_reachable("postgresql://u:p@h/db")

    assert result is False
    assert any(r.levelno == logging.WARNING for r in caplog.records)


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
