"""Storage readiness never implies accepted work, a running worker or open intake."""

import pytest
from src.infrastructure.composition import parts
from src.infrastructure.persistence.manager_responsibility_repository import (
    PostgresManagerResponsibilityRepository,
)


def test_responsibility_storage_is_off_without_resolving_database(monkeypatch):
    for flag in ("MANAGER_CONVERSATIONS_ENABLED", "MANAGER_MESSAGE_PROCESSING_ENABLED"):
        monkeypatch.delenv(flag, raising=False)
    monkeypatch.setattr(
        parts.config, "state_db_dsn", lambda: (_ for _ in ()).throw(AssertionError())
    )
    assert parts.build_manager_responsibility_repository() is None


@pytest.mark.parametrize(
    "flag", ["MANAGER_CONVERSATIONS_ENABLED", "MANAGER_MESSAGE_PROCESSING_ENABLED"]
)
def test_responsibility_storage_builds_without_opening_connection(monkeypatch, flag):
    for name in ("MANAGER_CONVERSATIONS_ENABLED", "MANAGER_MESSAGE_PROCESSING_ENABLED"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(flag, "1")
    monkeypatch.setenv("MANAGER_RETENTION_POLICY_REF", "retention:synthetic-work")
    monkeypatch.setenv("MANAGER_RETENTION_SECONDS", "3600")
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "postgresql://unopened")
    monkeypatch.setattr(
        parts.config, "_conn_factory", lambda _: lambda: (_ for _ in ()).throw(AssertionError())
    )
    assert isinstance(
        parts.build_manager_responsibility_repository(), PostgresManagerResponsibilityRepository
    )


@pytest.mark.parametrize("missing", ["MANAGER_RETENTION_POLICY_REF", "MANAGER_RETENTION_SECONDS"])
def test_responsibility_storage_needs_explicit_retention(monkeypatch, missing):
    monkeypatch.setenv("MANAGER_CONVERSATIONS_ENABLED", "1")
    monkeypatch.setenv("MANAGER_RETENTION_POLICY_REF", "retention:synthetic-work")
    monkeypatch.setenv("MANAGER_RETENTION_SECONDS", "3600")
    monkeypatch.delenv(missing)
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "postgresql://unopened")
    with pytest.raises(RuntimeError):
        parts.build_manager_responsibility_repository()
