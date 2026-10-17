"""The signed CHECK lookup needs canonical current metadata binding before private RLS."""

from dataclasses import asdict, replace
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import PermissionDenied
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.persistence.manager_agent_followups import (
    PostgresManagerAgentFollowups,
    _json,
)
from src.infrastructure.persistence.manager_repository_access import PostgresManagerRepositoryAccess
from test.unit.domain.test_manager_agent_operational_input import NOW, source


class Cursor:
    def __init__(self, snapshot, access, *, current_role=None, membership_store=None):
        self.snapshot, self.access = snapshot, access
        self.current_role = current_role or access.role
        self.membership_store = membership_store
        self.member_id = str(uuid4())
        self.gucs, self.calls = {}, []
        self.row = None
        self.connection = SimpleNamespace(execute=self.connection_execute)

    def connection_execute(self, sql, params=()):
        self.calls.append((sql, params))

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        if "SELECT set_config" in sql:
            self.gucs[params[0]] = params[1]
            self.row = None
        elif "FROM pg_roles" in sql:
            self.row = {"rolname": "app", "rolsuper": False, "rolbypassrls": False}
        elif sql.startswith("SELECT id::text,store_id::text"):
            self.row = (
                {"id": self.member_id, "store_id": self.membership_store}
                if self.current_role == self.access.role
                and (
                    self.access.role in {"owner", "hq_admin"}
                    or self.membership_store in self.access.authorized_store_ids
                )
                else None
            )
        elif sql.startswith("SELECT role FROM tenant_memberships"):
            self.row = {"role": self.current_role}
        elif "FROM tenant_memberships" in sql:
            self.row = {"store_id": self.membership_store}
        elif "FROM proactive_service_principals" in sql:
            self.row = None
        elif "FROM stores" in sql:
            self.row = {"id": self.snapshot.scope.store_id}
        elif sql.startswith("SELECT s.payload"):
            # 0140 SELECT RLS calls 0139 manager_repository_scope_allowed:
            # actor JWT alone cannot read; a real current membership ref is needed.
            allowed = (
                self.gucs.get("app.manager_principal_kind") == "human"
                and self.gucs.get("app.manager_membership_ref") == self.member_id
            )
            self.row = (
                {
                    "payload": _json(asdict(self.snapshot)),
                    "case_id": self.snapshot.case_id,
                    "store_id": self.snapshot.scope.store_id,
                }
                if allowed and self.snapshot.expires_at > NOW
                else None
            )
        elif "clock_timestamp() AS now" in sql:
            self.row = {"now": NOW}
        else:
            raise AssertionError(sql)

    def fetchone(self):
        return self.row

    def fetchall(self):
        return [self.row] if self.row else []


def prepared(monkeypatch, role="owner", *, member_role=None, different_store=False):
    from datetime import timedelta

    from src.infrastructure.persistence import manager_agent_followups as module

    value = source()
    due = NOW + timedelta(seconds=3)
    snapshot = replace(
        value.accepted_snapshot,
        reviewed_payload=replace(
            value.accepted_snapshot.reviewed_payload,
            due_at=due,
            tool_arguments={"autonomous_declaration": {"kind": "check"}},
        ),
    )
    access = ConversationAccess(
        snapshot.scope.tenant_id,
        snapshot.accepted_by,
        frozenset({snapshot.scope.store_id}),
        role,
    )
    membership_store = str(uuid4()) if different_store else snapshot.scope.store_id
    cursor = Cursor(snapshot, access, current_role=member_role, membership_store=membership_store)
    records = []
    cases = SimpleNamespace(
        lock_in_transaction=lambda cur, *_args, **_kw: (
            records.append("case-lock") or value.current_case
        ),
        compare_and_set_in_transaction=lambda cur, change, *_args, **_kw: (
            records.append("case-write") or change.case
        ),
    )
    ledger = SimpleNamespace(
        _select=lambda *_args: None,
        _schedule_case=lambda cur, case, **args: records.append((case, args)) or "scheduled",
    )
    adapter = PostgresManagerAgentFollowups(
        lambda: None,
        operational_sources=SimpleNamespace(
            _metadata=PostgresManagerRepositoryAccess(lambda: None)
        ),
        cases=cases,
        ledger=ledger,
        work_sources=None,
        retention_policy_ref="retention:unit",
        retention_seconds=86400,
    )
    monkeypatch.setattr(module, "db_now", lambda *_args: NOW)
    return adapter, cursor, access, snapshot, records


@pytest.mark.parametrize("role", ["owner", "hq_admin", "store_manager"])
def test_actual_adapter_binds_current_metadata_before_loading_signed_check(monkeypatch, role):
    adapter, cursor, access, snapshot, records = prepared(monkeypatch, role)
    assert (
        adapter.activate_accepted_check_in_transaction(
            cursor, snapshot_id=snapshot.snapshot_id, access=access
        )
        == "scheduled"
    )
    select_index = next(
        i for i, (sql, _) in enumerate(cursor.calls) if sql.startswith("SELECT s.payload")
    )
    bind_index = next(
        i
        for i, (sql, args) in enumerate(cursor.calls)
        if "set_config" in sql and args[0] == "app.manager_membership_ref"
    )
    assert bind_index < select_index
    assert records[-1][0].lifecycle is CaseLifecycle.MONITORING
    assert records[-1][1]["due_at"] == snapshot.reviewed_payload.due_at
    assert records[-1][1]["now"] == snapshot.accepted_at


def test_original_role_loss_is_rejected_before_private_read_or_case_mutation(monkeypatch):
    adapter, cursor, access, snapshot, records = prepared(monkeypatch, member_role="hq_admin")
    with pytest.raises(PermissionDenied):
        adapter.activate_accepted_check_in_transaction(
            cursor, snapshot_id=snapshot.snapshot_id, access=access
        )
    assert not any(sql.startswith("SELECT s.payload") for sql, _ in cursor.calls)
    assert records == []


@pytest.mark.parametrize("role", ["owner", "hq_admin"])
def test_tenant_wide_current_role_pinned_elsewhere_preserves_signed_store(monkeypatch, role):
    adapter, cursor, access, snapshot, records = prepared(monkeypatch, role, different_store=True)
    assert (
        adapter.activate_accepted_check_in_transaction(
            cursor, snapshot_id=snapshot.snapshot_id, access=access
        )
        == "scheduled"
    )
    assert records[-1][0].store_id == snapshot.scope.store_id


def test_metadata_binding_does_not_make_expired_signed_acceptance_visible(monkeypatch):
    adapter, cursor, access, snapshot, records = prepared(monkeypatch)
    cursor.snapshot = replace(snapshot, expires_at=NOW)
    with pytest.raises(PermissionDenied):
        adapter.activate_accepted_check_in_transaction(
            cursor, snapshot_id=snapshot.snapshot_id, access=access
        )
    assert records == []


def test_current_store_manager_membership_elsewhere_cannot_bind_the_signed_store(monkeypatch):
    adapter, cursor, access, snapshot, records = prepared(
        monkeypatch, "store_manager", different_store=True
    )
    with pytest.raises(PermissionDenied):
        adapter.activate_accepted_check_in_transaction(
            cursor, snapshot_id=snapshot.snapshot_id, access=access
        )
    assert not any(sql.startswith("SELECT s.payload") for sql, _ in cursor.calls)
    assert records == []
