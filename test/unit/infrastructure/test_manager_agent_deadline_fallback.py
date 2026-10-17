"""Automatic deadline Cases use actual service audit and information-only authority."""

from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.application.automations.create_automation_run import PlatformServicePrincipal
from src.domain.entities.manager_agent_followup import (
    prepare_manager_agent_assessment,
    record_manager_agent_result,
)
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import PermissionDenied
from src.domain.value_objects.manager import CaseLifecycle, EffectCapability
from src.infrastructure.persistence.manager_agent_case_wakeups import (
    PostgresManagerAgentCaseWakeups,
)
from test.unit.domain.test_source_event_receipt import _claimed

NOW = datetime(2026, 10, 9, 3, tzinfo=UTC)


class CreationBoundary(Exception):
    pass


def prepared(monkeypatch, *, service_available=True):
    from src.infrastructure.persistence import manager_agent_case_wakeups as module

    receipt = replace(_claimed(), source="grant.deadline_alerts")
    principal = PlatformServicePrincipal(receipt.tenant_id, str(uuid4()), "current-v1", 0, True)
    owner = ConversationAccess(
        receipt.tenant_id, str(uuid4()), frozenset({receipt.store_id}), "owner"
    )
    observed, changes, bound_actor = [], [], [None]

    class Cursor:
        row = None

        def execute(self, sql, args=None):
            observed.append(("sql", sql))
            if "manager_agent_receipt_targets" in sql or "manager_agent_deadline_owner" in sql:
                assert bound_actor[0] is None, "discovery requires the tenant-worker metadata scope"
            if "manager_agent_deadline_owner" in sql:
                self.row = {"accepted_by": owner.actor_id, "acting_for_role": owner.role}
            elif "FROM agent_manager_deadline_sources" in sql:
                self.row = {
                    "expires_at": NOW + timedelta(days=14),
                    "grant_id": str(uuid4()),
                    "retention_policy_ref": "retention:deadline",
                }
            else:
                self.row = None

        def fetchone(self):
            return self.row

        def fetchall(self):
            return []

    @contextmanager
    def transaction(*args):
        yield Cursor()

    def resolve(cur, tenant):
        observed.append(("principal", principal.principal_id))
        if not service_available:
            raise PermissionDenied("canonical current service unavailable")
        return principal

    class Cases:
        def __init__(self, factory):
            pass

        def create_in_transaction(self, cur, change, scope, *, store_id):
            observed.append(("create", change.event.actor_ref))
            changes.append(change)
            raise CreationBoundary

    def bind_service(cur, scope, actor):
        bound_actor[0] = actor.principal_id
        observed.append(("bind_service", actor.principal_id))

    def bind_owner(cur, access, store, metadata):
        bound_actor[0] = access.actor_id
        observed.append(("acting_for", access.actor_id))

    sources = SimpleNamespace(
        _connect=lambda: None,
        _access=SimpleNamespace(resolve=lambda req: owner),
        _metadata=SimpleNamespace(bind_in_transaction=bind_service),
    )
    native = PostgresManagerAgentCaseWakeups(sources, SimpleNamespace())
    monkeypatch.setattr(module, "tenant_transaction", transaction)
    monkeypatch.setattr(module, "source_mismatch_in_transaction", lambda *args: None)
    monkeypatch.setattr(module, "resolve_platform_service_principal_from_cursor", resolve)
    monkeypatch.setattr(module, "db_now", lambda cur: NOW)
    monkeypatch.setattr(module, "bind_operational_actor", bind_owner)
    monkeypatch.setattr(module, "PostgresManagerCaseRepository", Cases)
    return native, receipt, principal, owner, observed, changes


def test_actual_deadline_creation_uses_verified_service_actor_before_case_and_keeps_acting_for(
    monkeypatch,
):
    native, receipt, principal, owner, observed, changes = prepared(monkeypatch)
    with pytest.raises(CreationBoundary):
        native.ensure_source(receipt, owner=receipt.lease_owner, salt_version="s1")
    assert observed.index(("principal", principal.principal_id)) < observed.index(
        ("create", principal.principal_id)
    )
    assert ("acting_for", owner.actor_id) in observed
    assert changes[0].event.actor_type == "platform_service_account"
    assert changes[0].event.actor_ref == principal.principal_id
    assert changes[0].event.actor_ref != owner.actor_id
    assert changes[0].case.approval_refs == ()


def test_missing_current_service_never_reaches_deadline_owner_or_case_creation(monkeypatch):
    native, receipt, _, _, observed, changes = prepared(monkeypatch, service_available=False)
    with pytest.raises(PermissionDenied, match="service unavailable"):
        native.ensure_source(receipt, owner=receipt.lease_owner, salt_version="s1")
    assert changes == []
    assert not any(
        kind == "sql" and "manager_agent_deadline_owner" in value for kind, value in observed
    )


def test_source_only_information_case_records_assessment_without_granting_business_writes(
    monkeypatch,
):
    native, receipt, principal, _, _, changes = prepared(monkeypatch)
    with pytest.raises(CreationBoundary):
        native.ensure_source(receipt, owner=receipt.lease_owner, salt_version="s1")
    case = changes[0].case
    assert case.effect_capability is EffectCapability.READ_ONLY
    params = dict(
        tenant_id=case.tenant_id,
        store_id=case.store_id,
        receipt_id=str(uuid4()),
        actor_ref=principal.principal_id,
        now=NOW,
    )
    steps = prepare_manager_agent_assessment(case=case, **params)
    assert [change.case.lifecycle for change in steps] == [
        CaseLifecycle.ASSESSING,
        CaseLifecycle.PLANNED,
        CaseLifecycle.EXECUTING,
    ]
    result = record_manager_agent_result(
        case=steps[-1].case,
        tenant_id=case.tenant_id,
        store_id=case.store_id,
        event_id=str(uuid4()),
        idempotency_key="read-only-observation",
        actor_ref=principal.principal_id,
        result_ref="manager-agent-case-result:observed",
        run_ref="manager-run:actual",
        now=NOW,
    )
    assert result.case.version == case.version + 4
    assert result.case.lifecycle is CaseLifecycle.EXECUTING
    assert result.case.resolved_at is None and result.case.approval_refs == ()
    assert (
        prepare_manager_agent_assessment(
            case=replace(case, effect_capability=EffectCapability.INTERNAL_WRITE), **params
        )
        == ()
    )
