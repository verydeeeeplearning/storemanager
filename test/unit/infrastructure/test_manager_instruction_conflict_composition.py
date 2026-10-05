"""Closed instruction storage assembly, with existing tenant proof keys and finite retention."""

import json

import pytest
from src.infrastructure.composition import parts
from src.infrastructure.persistence.manager_instruction_conflict_repository import (
    PostgresManagerInstructionConflictRepository,
)

TENANT = "11111111-1111-1111-1111-111111111111"


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("MANAGER_INSTRUCTION_CONFLICTS_ENABLED", "1")
    monkeypatch.setenv("MANAGER_RETENTION_POLICY_REF", "retention:synthetic")
    monkeypatch.setenv("MANAGER_RETENTION_SECONDS", "3600")
    monkeypatch.setenv("MANAGER_DECISION_VALIDATION_KEYS_JSON", json.dumps({TENANT: "aa" * 32}))
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "postgresql://unopened")
    monkeypatch.setattr(
        parts.config, "_conn_factory", lambda _: lambda: (_ for _ in ()).throw(AssertionError())
    )


@pytest.mark.parametrize("value", [None, "", "0", "false", "unexpected"])
def test_disabled_instruction_storage_reads_no_dependencies(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("MANAGER_INSTRUCTION_CONFLICTS_ENABLED", raising=False)
    else:
        monkeypatch.setenv("MANAGER_INSTRUCTION_CONFLICTS_ENABLED", value)
    monkeypatch.setattr(
        parts.config, "state_db_dsn", lambda: (_ for _ in ()).throw(AssertionError())
    )
    assert parts.build_manager_instruction_conflict_repository() is None


def test_explicit_instruction_storage_assembles_without_connecting_or_starting_worker(configured):
    result = parts.build_manager_instruction_conflict_repository()
    assert isinstance(result, PostgresManagerInstructionConflictRepository)
    assert result._keys == {TENANT: bytes.fromhex("aa" * 32)}
    assert result._retention == 3600
    assert result._retention_ref == "retention:synthetic"


@pytest.mark.parametrize(
    "missing",
    [
        "MANAGER_RETENTION_POLICY_REF",
        "MANAGER_RETENTION_SECONDS",
        "MANAGER_DECISION_VALIDATION_KEYS_JSON",
    ],
)
def test_missing_explicit_proof_or_retention_fails_closed(configured, monkeypatch, missing):
    monkeypatch.delenv(missing)
    with pytest.raises(RuntimeError):
        parts.build_manager_instruction_conflict_repository()


@pytest.mark.parametrize(
    "keys",
    [{}, {TENANT: "bad-hex"}, {TENANT: "aa" * 31}, {"not-tenant": "aa" * 32}, {TENANT: True}],
)
def test_no_empty_forged_or_short_tenant_proof_keys(configured, monkeypatch, keys):
    monkeypatch.setenv("MANAGER_DECISION_VALIDATION_KEYS_JSON", json.dumps(keys))
    with pytest.raises(RuntimeError):
        parts.build_manager_instruction_conflict_repository()


def test_manager_http_service_uses_the_same_explicit_instruction_owner(configured):
    service = parts.build_manager_service()
    assert isinstance(service._instruction_conflicts, PostgresManagerInstructionConflictRepository)


def test_unconfigured_database_keeps_instruction_storage_closed(configured, monkeypatch):
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: None)
    assert parts.build_manager_instruction_conflict_repository() is None
