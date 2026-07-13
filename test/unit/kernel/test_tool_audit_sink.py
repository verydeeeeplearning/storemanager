from __future__ import annotations

import json

import pytest
from psycopg.errors import UniqueViolation
from src.infrastructure.kernel.tool_audit_sink import RepositoryToolAuditSink


class _Repository:
    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}

    def insert(self, entity, row, scope):  # noqa: ANN001, ANN201
        assert entity == "audit_log"
        assert scope.tenant_id == row["tenant_id"]
        if row["id"] in self.rows:
            raise UniqueViolation("duplicate")
        self.rows[row["id"]] = dict(row)
        return row

    def query(self, entity, filters, scope):  # noqa: ANN001, ANN201
        assert entity == "audit_log"
        row = self.rows.get(filters["id"])
        return [row] if row is not None and row["tenant_id"] == scope.tenant_id else []


def _event(**changes: str) -> dict[str, str]:
    event = {
        "audit_event_id": "tool:tenant:run:call:authorize",
        "event": "authorize",
        "tenant_id": "11111111-1111-1111-1111-111111111111",
        "actor_id": "22222222-2222-2222-2222-222222222222",
        "actor_role": "store_mgr",
        "run_id": "run-1",
        "trace_id": "trace-1",
        "tool_call_id": "call-1",
        "tool_name": "state_query",
        "category": "read",
        "risk_tier": "R0",
        "policy_version": "pv1",
        "tool_registry_version": "tools-v1",
        "decision": "EXECUTE_SYNC",
        "payload_hash": "abc",
    }
    event.update(changes)
    return event


def test_repository_tool_audit_is_idempotent_and_omits_unknown_fields():
    repository = _Repository()
    sink = RepositoryToolAuditSink(repository)  # type: ignore[arg-type]
    event = _event(raw_arguments="must-not-persist")

    sink.record(event)
    sink.record(event)

    assert len(repository.rows) == 1
    persisted = next(iter(repository.rows.values()))
    assert persisted["action"] == "tool_policy.authorize"
    assert persisted["target"] == "call-1"
    assert "raw_arguments" not in json.loads(persisted["diff_ref"])


def test_repository_tool_audit_rejects_same_event_id_with_changed_payload():
    repository = _Repository()
    sink = RepositoryToolAuditSink(repository)  # type: ignore[arg-type]
    sink.record(_event())

    with pytest.raises(ValueError, match="collided"):
        sink.record(_event(decision="DENY"))
