"""Only a new current claim can settle a committed terminal result after a hard exit."""

from contextlib import nullcontext
from dataclasses import asdict, replace
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import PermissionDenied, RunStopRequested
from src.domain.services.async_handoff import VersionUnavailable
from src.domain.value_objects.manager import CaseLifecycle
from src.infrastructure.persistence.manager_agent_followups import PostgresManagerAgentFollowups
from test.builders import make_run_context
from test.unit.domain.test_manager_agent_operational_input import NOW, source


class Cursor:
    def __init__(self, receipt):
        self.receipt, self.sql = receipt, []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, statement, parameters=()):
        self.sql.append(statement)
        return self

    def fetchone(self):
        return {"now": NOW} if "AS now" in self.sql[-1] else self.receipt


class Connection:
    def __init__(self, cursor):
        self.cur = cursor

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def transaction(self):
        return nullcontext()

    def cursor(self, **kwargs):
        return self.cur


@pytest.fixture
def recovery(monkeypatch):
    item = source()
    item = replace(
        item,
        current_case=replace(
            item.current_case,
            version=2,
            lifecycle=CaseLifecycle.RESOLVED,
            resolved_at=NOW,
        ),
    )
    access = ConversationAccess(
        item.wakeup.tenant_id,
        item.wakeup.acting_for_actor_id,
        frozenset({item.wakeup.store_id}),
        role="owner",
    )
    ctx = make_run_context(
        capability="mgr01",
        tenant_id=access.tenant_id,
        store_id=item.wakeup.store_id,
        run_id=item.wakeup.run_id,
        actor_id=str(uuid4()),
        actor_role="platform_service_account",
        auth_type="platform_service_account",
        caller_actor_id=access.actor_id,
    )
    ctx = replace(ctx, run_version=8, lease_owner="new-worker")
    run = dict(
        runtime_identity=asdict(ctx.identity),
        run_version=8,
        lease_owner="new-worker",
        lease_expires_at=NOW + timedelta(hours=1),
        status="running",
        stop_requested_at=None,
    )
    receipt_id, arguments_hash = PostgresManagerAgentFollowups._key(
        ctx, "complete_case", item.current_case.case_id, "complete-runtime-call", {}
    )
    receipt = dict(
        receipt_id=receipt_id,
        run_id=ctx.identity.run_id,
        case_id=item.current_case.case_id,
        tool_call_id="complete-runtime-call",
        action="complete_case",
        before_version=1,
        after_version=2,
        result_ref=f"manager-agent-completion:{receipt_id}",
        terminal=True,
        producer_run_version=7,
        producer_lease_owner="dead-worker",
        created_at=NOW - timedelta(seconds=1),
        expires_at=NOW + timedelta(hours=1),
        args_sha256=arguments_hash,
        result_case={"lifecycle": "resolved"},
    )
    cur, checked = Cursor(receipt), []
    adapter = PostgresManagerAgentFollowups.__new__(PostgresManagerAgentFollowups)
    adapter._connect = lambda: Connection(cur)

    def current(cursor, actual, context, **values):
        checked.append((cursor, actual, context, values))
        if adapter.denied:
            raise PermissionDenied("current owner/service/source/Case is unavailable")
        return adapter.source

    adapter.source, adapter.denied = item, False
    adapter._sources = SimpleNamespace(
        resolve_access=lambda _: access, validate_for_finalize_in_transaction=current
    )
    monkeypatch.setattr(
        "src.infrastructure.persistence.manager_agent_followups.GucTenantScope.apply",
        lambda *args: None,
    )
    monkeypatch.setattr(
        "src.infrastructure.persistence.manager_agent_followups.require_store_in_scope",
        lambda *args: None,
    )
    monkeypatch.setattr(
        "src.infrastructure.persistence.manager_agent_followups.PostgresManagerAgentMessages._run",
        lambda *args, **kwargs: run,
    )
    monkeypatch.setattr(
        "src.infrastructure.persistence.manager_agent_followups.resolve_platform_service_principal_from_cursor",
        lambda *args: SimpleNamespace(principal_id=ctx.identity.actor_id),
    )
    return adapter, ctx, cur, run, checked


def test_new_current_claim_reads_exact_old_terminal_evidence_without_any_mutation(recovery):
    adapter, ctx, cur, run, checked = recovery
    proof = adapter.recover_terminal_receipt(ctx)
    assert proof.producer_run_version == 7 and proof.producer_lease_owner == "dead-worker"
    assert proof.arguments_sha256 == cur.receipt["args_sha256"]
    assert proof.result_lifecycle == "resolved" and not proof.own_run_stop
    assert checked[0][2] is ctx and checked[0][3]["lock"] is True
    assert all(statement.lstrip().startswith("SELECT") for statement in cur.sql)
    old = replace(ctx, run_version=7, lease_owner="dead-worker")
    with pytest.raises(PermissionDenied):
        adapter.terminal_receipt(old)


@pytest.mark.parametrize(
    "change",
    [
        "old_context",
        "same_generation",
        "expired_receipt",
        "case_version",
        "lifecycle",
        "external_stop",
        "expired_lease",
        "terminal_run",
        "identity",
        "source_denied",
        "action_state",
    ],
)
def test_recovery_never_restores_stale_or_changed_execution_authority(recovery, change):
    adapter, ctx, cur, run, checked = recovery
    if change == "old_context":
        ctx = replace(ctx, run_version=7, lease_owner="dead-worker")
    elif change == "same_generation":
        cur.receipt["producer_run_version"] = ctx.run_version
    elif change == "expired_receipt":
        cur.receipt["expires_at"] = NOW
    elif change == "case_version":
        adapter.source = replace(
            adapter.source, current_case=replace(adapter.source.current_case, version=3)
        )
    elif change == "lifecycle":
        cur.receipt["result_case"]["lifecycle"] = "needs_takeover"
    elif change == "external_stop":
        run["stop_requested_at"] = NOW
    elif change == "expired_lease":
        run["lease_expires_at"] = NOW
    elif change == "terminal_run":
        run["status"] = "completed"
    elif change == "identity":
        run["runtime_identity"] = {}
    elif change == "action_state":
        cur.receipt["action"] = "handover"
    else:
        adapter.denied = True
    with pytest.raises((PermissionDenied, VersionUnavailable, RunStopRequested)):
        adapter.recover_terminal_receipt(ctx)
    assert checked and all(statement.lstrip().startswith("SELECT") for statement in cur.sql)
