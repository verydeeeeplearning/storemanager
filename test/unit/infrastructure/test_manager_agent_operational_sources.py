from dataclasses import asdict, replace
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.domain.entities.source_event_receipt import source_payload_hash
from src.domain.errors import PermissionDenied
from src.infrastructure.persistence.autonomous_manager_intents import _json
from src.infrastructure.persistence.manager_agent_operational_sources import (
    PostgresManagerAgentOperationalSources,
)
from src.infrastructure.persistence.manager_case_repository import _case_values
from test.builders import make_identity, make_run_context
from test.unit.domain.test_manager_agent_operational_input import NOW, access, source


class Cursor:
    def __init__(self, value, context, *, current_version=None):
        self.value, self.context = value, context
        self.version = current_version or value.current_case.version
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append(sql)
        if sql.startswith("SELECT * FROM manager_cases"):
            raw = _case_values(replace(self.value.current_case, version=self.version))
            self.row = {k: getattr(v, "obj", v) for k, v in raw.items()}
        elif sql.startswith("SELECT w.*"):
            wake = self.value.wakeup
            self.row = {
                **asdict(wake),
                "kind": wake.kind.value,
                "message_id": None,
                "run_id": wake.run_id,
                "accepted_snapshot_id": self.value.accepted_snapshot.snapshot_id,
                "grant_alert_id": None,
                "round_id": None,
                "frozen_case_version": self.value.current_case.version,
                "business_date": self.value.business_date,
                "retention_policy_ref": self.value.retention_policy_ref,
                "source_payload_sha256": "b" * 64,
            }
        elif sql.startswith("SELECT s.payload"):
            self.row = {"payload": _json(asdict(self.value.accepted_snapshot))}
        elif sql.startswith("SELECT runtime_identity"):
            self.row = {"runtime_identity": asdict(self.context.identity)}
        else:
            self.row = None

    def fetchone(self):
        return self.row

    def fetchall(self):
        return []


def prepared(monkeypatch, *, current_version=None):
    from src.infrastructure.persistence import manager_agent_operational_sources as module

    value = source()
    snapshot = value.accepted_snapshot
    digest = source_payload_hash(
        {
            "case_id": value.current_case.case_id,
            "snapshot_id": snapshot.snapshot_id,
            "review_hash": snapshot.review_hash,
            "source_hash": "b" * 64,
            "business_date": value.business_date.isoformat(),
        }
    )
    value = replace(value, wakeup=replace(value.wakeup, source_sha256=digest))
    principal = SimpleNamespace(
        principal_id=str(uuid4()), credential_version="cred-v1", revocation_epoch=1
    )
    identity = make_identity(
        tenant_id=value.wakeup.tenant_id,
        store_id=value.wakeup.store_id,
        run_id=value.wakeup.run_id,
        actor_id=principal.principal_id,
        actor_role="platform_service_account",
        auth_type="platform_service_account",
        caller_actor_id=value.wakeup.acting_for_actor_id,
        authority_context=PostgresManagerAgentOperationalSources.authority(
            value.wakeup, principal, value.current_case.version, value.business_date
        ),
    )
    context = replace(make_run_context(), identity=identity, capability="mgr01")
    adapter = PostgresManagerAgentOperationalSources(
        lambda: None, access_resolver=SimpleNamespace()
    )
    monkeypatch.setattr(module, "bind_operational_actor", lambda *_args: None)
    monkeypatch.setattr(
        module, "resolve_platform_service_principal_from_cursor", lambda *_args: principal
    )
    monkeypatch.setattr(module, "db_now", lambda *_args: NOW)
    monkeypatch.setattr(adapter, "_origin", lambda *_args: ("b" * 64, None))
    return adapter, Cursor(value, context, current_version=current_version), context, value


def test_actual_adapter_restores_retained_snapshot_without_private_message_or_conversation_read(
    monkeypatch,
):
    adapter, cursor, context, value = prepared(monkeypatch)
    actual = adapter.validate_in_transaction(
        cursor, access(value), context, case_id=value.current_case.case_id, lock=True
    )
    assert actual.accepted_snapshot == value.accepted_snapshot
    assert "FOR UPDATE" in cursor.calls[0]
    assert not any("agent_conversation" in sql for sql in cursor.calls)


def test_actual_adapter_rejects_other_case_before_any_data_read(monkeypatch):
    adapter, cursor, context, value = prepared(monkeypatch)
    with pytest.raises(PermissionDenied, match="another operational Case"):
        adapter.validate_in_transaction(cursor, access(value), context, case_id=str(uuid4()))
    assert cursor.calls == []


def test_actual_adapter_rejects_other_mutation_without_own_case_receipt_chain(monkeypatch):
    adapter, cursor, context, value = prepared(monkeypatch, current_version=2)
    with pytest.raises(PermissionDenied, match="version or terminal"):
        adapter.validate_in_transaction(
            cursor, access(value), context, case_id=value.current_case.case_id
        )


def test_actual_adapter_rejects_frozen_service_authority_change(monkeypatch):
    adapter, cursor, context, value = prepared(monkeypatch)
    forged = replace(context, identity=replace(context.identity, actor_id=str(uuid4())))
    with pytest.raises(PermissionDenied, match="service or frozen"):
        adapter.validate_in_transaction(
            cursor, access(value), forged, case_id=value.current_case.case_id
        )
