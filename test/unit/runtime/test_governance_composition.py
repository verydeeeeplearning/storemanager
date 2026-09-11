"""The product exposes governance reads separately from privileged execution."""

import pytest
from src.infrastructure.composition import parts
from src.infrastructure.governance import store


@pytest.mark.parametrize("cloud_storage", [False, True])
def test_governance_builder_injects_distinct_app_and_service_factories(monkeypatch, cloud_storage):
    connected = []
    captured = {}
    storage_port = object()

    class CaptureService:
        def __init__(self, conn_factory, service_conn_factory=None, *, storage=None):
            captured.update(app=conn_factory, service=service_conn_factory, storage=storage)

    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "app-dsn")
    monkeypatch.setattr(parts, "resolve_service_dsn", lambda: "service-dsn")
    monkeypatch.setattr(
        parts, "build_storage_adapter", lambda: storage_port if cloud_storage else None
    )
    monkeypatch.setattr(
        parts,
        "build_local_file_storage",
        lambda: (
            storage_port if not cloud_storage else pytest.fail("cloud adapter must take precedence")
        ),
    )
    monkeypatch.setattr(store, "PostgresGovernanceService", CaptureService)
    monkeypatch.setattr("psycopg.connect", lambda dsn: connected.append(dsn))
    parts.build_governance_service()
    assert captured["service"] is not None
    assert captured["storage"] is storage_port
    captured["app"]()
    captured["service"]()
    assert connected == ["app-dsn", "service-dsn"]


def test_missing_service_credentials_preserve_read_api_without_privilege_fallback(monkeypatch):
    captured = {}

    class CaptureService:
        def __init__(self, conn_factory, service_conn_factory=None, *, storage=None):
            captured.update(app=conn_factory, service=service_conn_factory, storage=storage)

    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "app-dsn")
    monkeypatch.setattr(parts, "resolve_service_dsn", lambda: None)
    monkeypatch.setattr(parts, "build_storage_adapter", lambda: None)
    monkeypatch.setattr(parts, "build_local_file_storage", lambda: None)
    monkeypatch.setattr(store, "PostgresGovernanceService", CaptureService)
    assert parts.build_governance_service() is not None
    assert captured["service"] is None
    assert captured["storage"] is None


def test_governance_without_state_database_is_unconfigured(monkeypatch):
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: None)
    assert parts.build_governance_service() is None
