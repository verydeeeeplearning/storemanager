"""Event metadata has explicit retention and stays opt-in before its consumers exist."""

import pytest
from src.infrastructure.composition import parts
from src.infrastructure.persistence.manager_event_repository import PostgresManagerEventRepository


def test_default_event_storage_does_not_resolve_database(monkeypatch):
    monkeypatch.delenv("MANAGER_CONVERSATIONS_ENABLED", raising=False)
    monkeypatch.delenv("MANAGER_MESSAGE_PROCESSING_ENABLED", raising=False)
    monkeypatch.setattr(
        parts.config, "state_db_dsn", lambda: (_ for _ in ()).throw(AssertionError())
    )
    assert parts.build_manager_event_repository() is None


@pytest.mark.parametrize("missing", ["MANAGER_RETENTION_POLICY_REF", "MANAGER_RETENTION_SECONDS"])
def test_event_storage_requires_explicit_retention(monkeypatch, missing):
    monkeypatch.setenv("MANAGER_CONVERSATIONS_ENABLED", "1")
    monkeypatch.setenv("MANAGER_RETENTION_POLICY_REF", "retention:synthetic-events")
    monkeypatch.setenv("MANAGER_RETENTION_SECONDS", "3600")
    monkeypatch.delenv(missing)
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "postgresql://unopened")
    with pytest.raises(RuntimeError):
        parts.build_manager_event_repository()


def test_configured_event_repository_is_constructed_without_connection(monkeypatch):
    monkeypatch.setenv("MANAGER_CONVERSATIONS_ENABLED", "1")
    monkeypatch.setenv("MANAGER_RETENTION_POLICY_REF", "retention:synthetic-events")
    monkeypatch.setenv("MANAGER_RETENTION_SECONDS", "3600")
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "postgresql://unopened")
    monkeypatch.setattr(
        parts.config, "_conn_factory", lambda _: lambda: (_ for _ in ()).throw(AssertionError())
    )
    assert isinstance(parts.build_manager_event_repository(), PostgresManagerEventRepository)


def test_event_storage_remains_available_to_live_processing_when_intake_is_off(monkeypatch):
    monkeypatch.delenv("MANAGER_CONVERSATIONS_ENABLED", raising=False)
    monkeypatch.setenv("MANAGER_MESSAGE_PROCESSING_ENABLED", "1")
    monkeypatch.setenv("MANAGER_RETENTION_POLICY_REF", "retention:synthetic-events")
    monkeypatch.setenv("MANAGER_RETENTION_SECONDS", "3600")
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "postgresql://unopened")
    monkeypatch.setattr(
        parts.config, "_conn_factory", lambda _: lambda: (_ for _ in ()).throw(AssertionError())
    )
    assert isinstance(parts.build_manager_event_repository(), PostgresManagerEventRepository)
