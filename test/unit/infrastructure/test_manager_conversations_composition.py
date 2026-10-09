"""PLAN68: a feature flag cannot substitute for a real message processor."""

from typing import NoReturn

import pytest
from src.infrastructure.composition import parts


def _refuse(*_args: object, **_kwargs: object) -> NoReturn:
    raise AssertionError("a closed feature must not open a connection")


def test_default_conversation_feature_does_not_open_a_connection(monkeypatch):
    monkeypatch.delenv("MANAGER_CONVERSATIONS_ENABLED", raising=False)
    monkeypatch.setattr(parts.config, "state_db_dsn", _refuse)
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
    monkeypatch.setattr(parts.config, "_conn_factory", lambda dsn: _refuse)
    service = parts.build_manager_conversations_service()
    assert service is not None
    assert service.processing_ready() is False


_WORKER_ENV = {
    "MANAGER_RUN_ADMISSION": "dev",
    "MANAGER_MESSAGE_PROCESSING_ENABLED": "1",
    "MANAGER_INTENTS_ENABLED": "1",
    "MANAGER_DECISIONS_ENABLED": "1",
    "MANAGER_MESSAGE_MAINTENANCE_DSN": "postgresql://unopened-maintenance-dsn",
    "RUNTIME_CANARY_SALT_VERSION": "synthetic-v1",
    "RUNTIME_ARTIFACT_MANIFEST_JSON": '{"schema_version": 2}',
    "SERVICE_VERSION": "synthetic-v1",
    "MANAGER_RETENTION_POLICY_REF": "retention:synthetic-test",
    "MANAGER_RETENTION_SECONDS": "86400",
    "MANAGER_DECISION_VALIDATION_KEYS_JSON": '{"tenant": "00"}',
    "MANAGER_SOURCE_FRESHNESS_SECONDS": "3600",
}


@pytest.fixture
def worker_env(monkeypatch):
    monkeypatch.setenv("APP_ENV", "dev")
    for name, value in _WORKER_ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "postgresql://unopened-test-dsn")
    return monkeypatch


def test_intake_opens_only_when_the_tick_worker_configuration_is_complete(worker_env):
    assert parts.manager_message_worker_configured() is True


@pytest.mark.parametrize("missing", sorted(_WORKER_ENV))
def test_any_missing_worker_setting_keeps_intake_closed(worker_env, missing):
    worker_env.delenv(missing)
    assert parts.manager_message_worker_configured() is False


def test_worker_probe_needs_the_state_database(worker_env):
    worker_env.setattr(parts.config, "state_db_dsn", lambda: None)
    assert parts.manager_message_worker_configured() is False


def test_agent_worker_does_not_require_the_old_decision_signature_settings(worker_env):
    worker_env.setenv("MANAGER_AGENT_ENABLED", "1")
    worker_env.setenv("MANAGER_ACCEPTED_INTENT_RETENTION_POLICY_REF", "retention:operational-test")
    worker_env.setenv("MANAGER_ACCEPTED_INTENT_RETENTION_SECONDS", "86400")
    worker_env.delenv("MANAGER_DECISIONS_ENABLED")
    worker_env.delenv("MANAGER_DECISION_VALIDATION_KEYS_JSON")
    assert parts.manager_message_worker_configured() is True
    worker_env.delenv("MANAGER_RETENTION_POLICY_REF")
    assert parts.manager_message_worker_configured() is False


@pytest.mark.parametrize(
    "missing",
    ["MANAGER_ACCEPTED_INTENT_RETENTION_POLICY_REF", "MANAGER_ACCEPTED_INTENT_RETENTION_SECONDS"],
)
def test_agent_worker_requires_the_actual_operational_acceptance_retention(worker_env, missing):
    worker_env.setenv("MANAGER_AGENT_ENABLED", "1")
    worker_env.setenv("MANAGER_ACCEPTED_INTENT_RETENTION_POLICY_REF", "retention:operational-test")
    worker_env.setenv("MANAGER_ACCEPTED_INTENT_RETENTION_SECONDS", "86400")
    worker_env.delenv(missing)
    assert parts.manager_message_worker_configured() is False


def test_conversation_service_reports_the_worker_probe(worker_env):
    worker_env.setenv("MANAGER_CONVERSATIONS_ENABLED", "1")
    worker_env.setenv("MANAGER_RETENTION_POLICY_REF", "retention:synthetic-test")
    worker_env.setenv("MANAGER_RETENTION_SECONDS", "86400")
    worker_env.setenv("MANAGER_CURSOR_SECRET", "test-only-signing-secret-at-least-32-bytes!")
    worker_env.setattr(parts.config, "_conn_factory", lambda dsn: _refuse)
    service = parts.build_manager_conversations_service()
    assert service is not None and service.processing_ready() is True
    worker_env.setenv("MANAGER_RUN_ADMISSION", "none")
    assert service.processing_ready() is False
