"""Processing storage composition does not imply a running model/intent consumer."""

from contextlib import contextmanager

import pytest
from src.infrastructure.composition import parts
from src.infrastructure.persistence.manager_message_processing import (
    PostgresManagerMessageProcessingRepository,
)


def test_default_processing_does_not_open_any_connection(monkeypatch):
    monkeypatch.delenv("MANAGER_MESSAGE_PROCESSING_ENABLED", raising=False)
    monkeypatch.setattr(
        parts.config, "state_db_dsn", lambda: (_ for _ in ()).throw(AssertionError())
    )
    assert parts.build_manager_message_processing_repository() is None


def test_processing_requires_separate_maintenance_configuration(monkeypatch):
    monkeypatch.setenv("MANAGER_MESSAGE_PROCESSING_ENABLED", "1")
    monkeypatch.delenv("MANAGER_MESSAGE_MAINTENANCE_DSN", raising=False)
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "postgresql://unopened-app")
    with pytest.raises(RuntimeError, match="maintenance"):
        parts.build_manager_message_processing_repository()


def test_processing_has_no_state_database_fallback(monkeypatch):
    monkeypatch.setenv("MANAGER_MESSAGE_PROCESSING_ENABLED", "1")
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: None)
    assert parts.build_manager_message_processing_repository() is None


def test_configured_repository_selects_narrow_maintenance_role(monkeypatch):
    class Connection:
        def __init__(self):
            self.statements = []
            self.committed = False

        def execute(self, sql):
            self.statements.append(sql)

        @contextmanager
        def transaction(self):
            yield self
            self.committed = True

    connections = []

    def connect(dsn):
        @contextmanager
        def factory():
            conn = Connection()
            connections.append((dsn, conn))
            yield conn

        return factory

    monkeypatch.setenv("MANAGER_MESSAGE_PROCESSING_ENABLED", "1")
    monkeypatch.setenv("MANAGER_MESSAGE_MAINTENANCE_DSN", "postgresql://unopened-maintenance")
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "postgresql://unopened-app")
    monkeypatch.setattr(parts.config, "_conn_factory", connect)
    repository = parts.build_manager_message_processing_repository()
    assert isinstance(repository, PostgresManagerMessageProcessingRepository)
    assert connections == []
    with repository._maintenance_connect():
        assert connections[0][1].committed is False
    dsn, conn = connections[0]
    assert dsn == "postgresql://unopened-maintenance"
    assert conn.statements == ["SET LOCAL ROLE manager_message_maintenance"]
    assert conn.committed is True
