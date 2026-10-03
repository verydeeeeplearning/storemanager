"""PLAN68: a feature flag cannot substitute for a real message processor."""

import pytest
from src.infrastructure.composition import parts


def test_default_conversation_feature_does_not_open_a_connection(monkeypatch):
    monkeypatch.delenv("MANAGER_CONVERSATIONS_ENABLED", raising=False)
    monkeypatch.setattr(
        parts.config, "state_db_dsn", lambda: (_ for _ in ()).throw(AssertionError())
    )
    assert parts.build_manager_conversations_service() is None


@pytest.mark.parametrize(
    "missing",
    ["MANAGER_RETENTION_POLICY_REF", "MANAGER_RETENTION_SECONDS", "MANAGER_CURSOR_SECRET"],
)
def test_enabled_feature_requires_explicit_privacy_and_cursor_configuration(monkeypatch, missing):
    monkeypatch.setenv("MANAGER_CONVERSATIONS_ENABLED", "1")
    monkeypatch.setenv("MANAGER_RETENTION_POLICY_REF", "retention:synthetic-test")
    monkeypatch.setenv("MANAGER_RETENTION_SECONDS", "86400")
    monkeypatch.setenv("MANAGER_CURSOR_SECRET", "test-only-signing-secret-at-least-32-bytes!")
    monkeypatch.delenv(missing)
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "postgresql://unopened-test-dsn")
    with pytest.raises(RuntimeError):
        parts.build_manager_conversations_service()


def test_read_service_does_not_claim_that_intake_worker_is_ready(monkeypatch):
    monkeypatch.setenv("MANAGER_CONVERSATIONS_ENABLED", "1")
    monkeypatch.setenv("MANAGER_RETENTION_POLICY_REF", "retention:synthetic-test")
    monkeypatch.setenv("MANAGER_RETENTION_SECONDS", "86400")
    monkeypatch.setenv("MANAGER_CURSOR_SECRET", "test-only-signing-secret-at-least-32-bytes!")
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "postgresql://unopened-test-dsn")
    monkeypatch.setattr(
        parts.config, "_conn_factory", lambda dsn: lambda: (_ for _ in ()).throw(AssertionError())
    )
    service = parts.build_manager_conversations_service()
    assert service is not None
    assert service.processing_ready() is False
