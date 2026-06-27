import logging
import sys

import pytest
from src.infrastructure.composition import (
    _checkpointer_ready,
    _postgres_reachable,
    build_model_gateway,
    build_okf_adapter,
    build_readiness_probe,
    build_tick_auth_secret,
    build_tick_runtime,
)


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


def test_prod_probe_reports_state_db_unhealthy_when_missing(
    _clear_dsn: None, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("APP_ENV", "prod")
    probe = build_readiness_probe(reachable=lambda _dsn: True)

    deps = list(probe())
    by_name = {dep.name: dep.healthy for dep in deps}

    assert by_name == {
        "state_db": False,
        "checkpointer": False,
        "admin_tenant_listing": False,
        "outbox_dispatcher": False,
        "model_gateway": False,
    }


def test_prod_probe_reports_all_runtime_dependencies(
    _clear_dsn: None, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("DATABASE_URL", "postgresql://app/db")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("TICK_OUTBOX_DISPATCHER", "real")
    probe = build_readiness_probe(
        reachable=lambda _dsn: True,
        checkpointer_ready=lambda: True,
        admin_tenant_listing_ready=lambda: True,
    )

    by_name = {dep.name: dep.healthy for dep in probe()}

    assert by_name == {
        "state_db": True,
        "checkpointer": True,
        "admin_tenant_listing": True,
        "outbox_dispatcher": True,
        "model_gateway": True,
    }


def test_checkpointer_ready_rejects_missing_schema(monkeypatch: pytest.MonkeyPatch):
    import src.infrastructure.runtime.checkpointer as cp

    class _Conn:
        closed = False

        def close(self) -> None:
            self.closed = True

    class _Saver:
        def __init__(self) -> None:
            self.conn = _Conn()

    saver = _Saver()
    monkeypatch.setattr(cp, "build_graph_checkpointer", lambda *_a, **_k: saver)
    monkeypatch.setattr(cp, "checkpoint_schema_ready", lambda _conn: False)

    assert _checkpointer_ready("postgresql://app/db") is False
    assert saver.conn.closed is True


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


def test_prod_requires_tick_shared_secret(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.delenv("TICK_SHARED_SECRET", raising=False)

    with pytest.raises(RuntimeError, match="TICK_SHARED_SECRET"):
        build_tick_auth_secret()


def test_prod_tick_runtime_requires_admin_dsn(_clear_dsn: None, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("DATABASE_URL", "postgresql://app/db")
    monkeypatch.delenv("STOREOS_ADMIN_DSN", raising=False)

    with pytest.raises(RuntimeError, match="STOREOS_ADMIN_DSN"):
        build_tick_runtime(dispatcher=lambda _ref: "ok")


def test_prod_tick_runtime_requires_dispatcher(_clear_dsn: None, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("DATABASE_URL", "postgresql://app/db")
    monkeypatch.setenv("STOREOS_ADMIN_DSN", "postgresql://admin/db")

    with pytest.raises(RuntimeError, match="dispatcher"):
        build_tick_runtime(driver=lambda **_kwargs: None)


def test_prod_tick_runtime_reports_empty_tenant_enumeration(
    _clear_dsn: None, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setattr(
        "src.infrastructure.composition._list_tenant_ids",
        lambda _admin_factory: [],
    )
    runner = build_tick_runtime(
        app_factory=lambda: None,
        admin_factory=lambda: None,
        driver=lambda **_kwargs: None,
        dispatcher=lambda _ref: "ok",
    )

    assert runner is not None
    report = runner()

    assert report["tenants"] == 0
    assert report["errors"] == ["__tenant_enumeration_empty__"]


def test_prod_model_gateway_requires_openai_key(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        build_model_gateway()


def test_prod_okf_adapter_requires_reader_dsn(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("KP_DATABASE_URL", "postgresql://writer/db")
    monkeypatch.delenv("KP_APP_DATABASE_URL", raising=False)

    with pytest.raises(RuntimeError, match="KP_APP_DATABASE_URL"):
        build_okf_adapter(embedder=lambda _text: [0.0] * 1536)
