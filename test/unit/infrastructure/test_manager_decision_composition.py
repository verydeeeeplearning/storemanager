"""Storage assembly cannot claim runtime readiness or invent validation keys."""

import json
from typing import Any, cast

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.composition import parts
from src.infrastructure.persistence.manager_decision_repository import (
    PostgresManagerDecisionRepository,
)

TENANT = "11111111-1111-1111-1111-111111111111"


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("MANAGER_DECISIONS_ENABLED", "1")
    monkeypatch.setenv("MANAGER_RETENTION_POLICY_REF", "retention:synthetic")
    monkeypatch.setenv("MANAGER_RETENTION_SECONDS", "3600")
    monkeypatch.setenv("MANAGER_SOURCE_FRESHNESS_SECONDS", "600")
    monkeypatch.setenv("MANAGER_DECISION_VALIDATION_KEYS_JSON", json.dumps({TENANT: "aa" * 32}))
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "postgresql://unopened")
    monkeypatch.setattr(
        parts.config, "_conn_factory", lambda _: lambda: (_ for _ in ()).throw(AssertionError())
    )


def build():
    return parts.build_manager_decision_repository(
        runtime_artifacts=cast(Any, object()), registry=cast(Any, object())
    )


def test_disabled_decision_storage_never_connects(monkeypatch):
    monkeypatch.delenv("MANAGER_DECISIONS_ENABLED", raising=False)
    monkeypatch.setattr(
        parts.config, "state_db_dsn", lambda: (_ for _ in ()).throw(AssertionError())
    )
    assert build() is None


def test_configured_decision_storage_uses_supplied_runtime_without_starting_worker(configured):
    assert isinstance(build(), PostgresManagerDecisionRepository)


@pytest.mark.parametrize(
    "missing", ["MANAGER_DECISION_VALIDATION_KEYS_JSON", "MANAGER_SOURCE_FRESHNESS_SECONDS"]
)
def test_missing_explicit_configuration_fails_closed(configured, monkeypatch, missing):
    monkeypatch.delenv(missing)
    with pytest.raises(RuntimeError):
        build()


@pytest.mark.parametrize("keys", [{}, {TENANT: "bad-hex"}, {TENANT: "aa" * 31}])
def test_empty_invalid_or_short_keys_cannot_open_decision_storage(configured, monkeypatch, keys):
    monkeypatch.setenv("MANAGER_DECISION_VALIDATION_KEYS_JSON", json.dumps(keys))
    with pytest.raises((RuntimeError, InvalidValue)):
        build()


@pytest.mark.parametrize("value", ["", "   ", "0", "31536001", "invalid"])
def test_source_freshness_is_explicit_and_bounded_before_assembly(configured, monkeypatch, value):
    monkeypatch.setenv("MANAGER_SOURCE_FRESHNESS_SECONDS", value)
    with pytest.raises(RuntimeError):
        build()
