"""Real PG proof for final async ToolResult audit and crash-safe replay."""

from __future__ import annotations

import json
import uuid

import pytest
from src.application.run_context import RunContextResolver
from src.domain.interfaces.ports import ActionRiskTier, RuntimeIdentity, ToolResult
from src.domain.value_objects.run_state import RunStatus
from src.infrastructure.kernel.policy_hook import StaticToolPolicyGateway
from src.infrastructure.kernel.run_state_store import PostgresRunStateStore
from src.infrastructure.kernel.tool_audit_sink import RepositoryToolAuditSink
from src.infrastructure.outbox.authorized_dispatcher import (
    AuthorizedOutboxDispatcher,
    PostgresAuthorizedSandboxLoader,
)
from src.infrastructure.outbox.worker import (
    OutboxService,
    PermanentDispatchError,
    RetryableDispatchError,
)
from src.infrastructure.persistence.supabase_repo import PostgresStateRepository
from src.infrastructure.runtime.artifacts import (
    RuntimeArtifactResolver,
    parse_runtime_artifact_manifest,
)
from src.infrastructure.runtime.tool_call_store import PostgresToolAuthorizationStore

from test.builders import make_identity, make_policy, make_tool_call

pytestmark = pytest.mark.integration


class _UnusedSandbox:
    def __init__(self, gateway: StaticToolPolicyGateway) -> None:
        self.gateway = gateway

    def execute(self, *_args, **_kwargs):  # pragma: no cover - defensive boundary
        raise AssertionError("notify outbox must not enter the sandbox executor")


class _RetryingMCP:
    tool_names = ("notify_attendance",)

    def __init__(self) -> None:
        self.calls = 0

    def execute(self, call, *_args):  # noqa: ANN001
        self.calls += 1
        return ToolResult(call.tool_call_id, False, error="mcp_timeout")

    def is_retryable_failure(self, tool_name: str, error: str | None) -> bool:
        return tool_name in self.tool_names and error == "mcp_timeout"


class _FinalReloadUnavailable:
    """Load valid dispatch authority, then simulate frozen snapshot loss."""

    def __init__(self, delegate) -> None:
        self.delegate = delegate

    def __call__(self, *args, **kwargs):
        return self.delegate(*args, **kwargs)

    def load_claimed(self, job, *, require_unexpired):  # noqa: ANN001
        if not require_unexpired:
            raise PermanentDispatchError("runtime artifact disappeared")
        return self.delegate.load_claimed(job, require_unexpired=True)


def _artifact_resolver(identity: RuntimeIdentity) -> RuntimeArtifactResolver:
    assert identity.model_name is not None
    return RuntimeArtifactResolver(
        parse_runtime_artifact_manifest(
            {
                "schema_version": 2,
                "deployment_id": "async-tool-result-test",
                "artifacts": [
                    {
                        "artifact_ref": "peo02-runtime-v1",
                        "capability": "peo02",
                        "graph_version": identity.graph_version,
                        "executable_digest": identity.executable_digest,
                        "prompt_version": identity.prompt_version,
                        "agent_version": identity.agent_version,
                        "model_name": identity.model_name,
                        "tool_registry_version": identity.tool_registry_version,
                        "model_policy_version": identity.model_policy_version,
                        "policy_version": identity.policy_version,
                        "okf_commit_sha": identity.okf_commit_sha,
                        "ruleset_version": identity.ruleset_version,
                    }
                ],
            }
        )
    )


def _direct_notify_outbox(
    *,
    tenant_id: str,
    store_id: str,
    app_conn_factory,
    scope,
):
    run_id = str(uuid.uuid4())
    actor_id = str(uuid.uuid4())
    identity = make_identity(
        tenant_id=tenant_id,
        store_id=store_id,
        run_id=run_id,
        actor_id=actor_id,
        actor_role="tenant",
        auth_type="platform_service_account",
    )
    policy = make_policy(
        tenant_id=tenant_id,
        allowed_tools={"notify_attendance": "R2"},
        budget_caps={
            "max_turns": 8,
            "step_budget": 40,
            "max_input_tokens": 1000,
            "max_output_tokens": 1000,
            "max_cost_krw": 1000,
            "max_no_progress_turns": 2,
            "max_repeated_tool_calls": 2,
        },
    )
    runs = PostgresRunStateStore(app_conn_factory)
    runs.create(identity, policy, scope, RunStatus.RUNNING, capability="peo02")
    context = RunContextResolver(run_store=runs).resolve(run_id, scope)
    call = make_tool_call(
        "notify_attendance",
        category="notify",
        tier=ActionRiskTier.R2,
        identity=identity,
        tool_call_id=str(uuid.uuid4()),
        arguments={"session_id": str(uuid.uuid4())},
        idempotency_key=f"notify:{run_id}",
    )
    gateway = StaticToolPolicyGateway(
        receipt_key=b"r" * 32,
        audit_sink=RepositoryToolAuditSink(PostgresStateRepository(app_conn_factory)),
    )
    decision = gateway.authorize(call, policy)
    assert decision.kind == "EXECUTE_SYNC"
    authorizations = PostgresToolAuthorizationStore(app_conn_factory)
    authorization_ref = authorizations.put(call, decision, context, scope)
    outbox = OutboxService(app_conn_factory)
    assert outbox.enqueue(
        idempotency_key=f"act:{run_id}",
        job_type="capability_act",
        payload_ref=authorization_ref,
        scope=scope,
    )
    with app_conn_factory() as conn, conn.transaction():
        scope.apply(conn)
        conn.execute(
            "UPDATE graph_runs SET status='completed' WHERE tenant_id=%s AND run_id=%s",
            (tenant_id, run_id),
        )
    loader = PostgresAuthorizedSandboxLoader(
        app_conn_factory,
        RunContextResolver(run_store=runs),
        authorizations,
        artifact_resolver=_artifact_resolver(identity),
    )
    return (
        call,
        gateway,
        AuthorizedOutboxDispatcher(
            loader,
            _UnusedSandbox(gateway),  # type: ignore[arg-type]
            gateway,
            lambda *_: "provider:notify-result-1",
        ),
    )


def _result_rows(pg_admin, tenant_id: str, tool_call_id: str):
    rows = pg_admin.execute(
        "SELECT diff_ref FROM audit_log WHERE tenant_id=%s AND target=%s "
        "AND action='tool_policy.record_result' ORDER BY ts,id",
        (tenant_id, tool_call_id),
    ).fetchall()
    return [json.loads(row["diff_ref"]) for row in rows]


def test_direct_async_tool_records_one_durable_result_after_dispatch(
    seed_tenants, app_conn_factory, pg_admin, scope_a
):
    tenant_id = seed_tenants["tenant_a"]
    call, _gateway, dispatcher = _direct_notify_outbox(
        tenant_id=tenant_id,
        store_id=seed_tenants["store_a"],
        app_conn_factory=app_conn_factory,
        scope=scope_a,
    )

    assert OutboxService(app_conn_factory).dispatch(scope_a, dispatcher) == 1
    assert OutboxService(app_conn_factory).dispatch(scope_a, dispatcher) == 0
    rows = _result_rows(pg_admin, tenant_id, call.tool_call_id)
    assert len(rows) == 1
    assert rows[0]["success"] == "True"
    assert rows[0]["result_ref"] == "provider:notify-result-1"


def test_result_audit_replay_is_idempotent_after_crash_before_outbox_finalize(
    seed_tenants, app_conn_factory, pg_admin, scope_a
):
    tenant_id = seed_tenants["tenant_a"]
    call, _gateway, dispatcher = _direct_notify_outbox(
        tenant_id=tenant_id,
        store_id=seed_tenants["store_a"],
        app_conn_factory=app_conn_factory,
        scope=scope_a,
    )
    hook_calls = 0

    def crash_after_audit(job, status, result_ref, error_code):
        nonlocal hook_calls
        dispatcher.record_final_result(job, status, result_ref, error_code)
        hook_calls += 1
        if hook_calls == 1:
            raise RuntimeError("crash after result audit")

    with pytest.raises(RuntimeError, match="crash after result audit"):
        OutboxService(app_conn_factory, tool_result_hook=crash_after_audit).dispatch(
            scope_a, dispatcher
        )
    leased = pg_admin.execute(
        "SELECT id,status FROM outbox WHERE tenant_id=%s AND idempotency_key=%s",
        (tenant_id, f"act:{call.identity.run_id}"),
    ).fetchone()
    assert leased["status"] == "leased"
    assert len(_result_rows(pg_admin, tenant_id, call.tool_call_id)) == 1

    pg_admin.execute(
        "UPDATE outbox SET lease_expires_at=now()-interval '1 second' WHERE id=%s",
        (leased["id"],),
    )
    assert OutboxService(app_conn_factory).dispatch(scope_a, dispatcher) == 1
    assert len(_result_rows(pg_admin, tenant_id, call.tool_call_id)) == 1


def test_result_audit_survives_lease_expiry_during_external_dispatch(
    seed_tenants, app_conn_factory, pg_admin, scope_a
):
    """The owning lease generation may close after a slow provider call.

    Expiry alone must not lose the terminal audit.  Conversely, the loader still
    binds the result to the exact owner/attempt generation, so a reclaimed lease
    cannot be closed by the stale worker.
    """

    tenant_id = seed_tenants["tenant_a"]
    call, gateway, dispatcher = _direct_notify_outbox(
        tenant_id=tenant_id,
        store_id=seed_tenants["store_a"],
        app_conn_factory=app_conn_factory,
        scope=scope_a,
    )

    def slow_provider(_payload_ref, idempotency_key, _tenant_id):
        pg_admin.execute(
            "UPDATE outbox SET lease_expires_at=now()-interval '1 second' "
            "WHERE tenant_id=%s AND idempotency_key=%s",
            (tenant_id, idempotency_key),
        )
        return "provider:slow-notify-result"

    dispatcher = AuthorizedOutboxDispatcher(
        dispatcher.loader,
        _UnusedSandbox(gateway),  # type: ignore[arg-type]
        gateway,
        slow_provider,
    )

    assert OutboxService(app_conn_factory).dispatch(scope_a, dispatcher) == 1
    row = pg_admin.execute(
        "SELECT status, attempts, lease_owner FROM outbox "
        "WHERE tenant_id=%s AND idempotency_key=%s",
        (tenant_id, f"act:{call.identity.run_id}"),
    ).fetchone()
    assert row == {"status": "dispatched", "attempts": 1, "lease_owner": None}
    rows = _result_rows(pg_admin, tenant_id, call.tool_call_id)
    assert len(rows) == 1
    assert rows[0]["success"] == "True"
    assert rows[0]["result_ref"] == "provider:slow-notify-result"


def test_reclaimed_lease_rejects_stale_worker_result_generation(
    seed_tenants, app_conn_factory, pg_admin, scope_a
):
    tenant_id = seed_tenants["tenant_a"]
    call, _gateway, dispatcher = _direct_notify_outbox(
        tenant_id=tenant_id,
        store_id=seed_tenants["store_a"],
        app_conn_factory=app_conn_factory,
        scope=scope_a,
    )
    service = OutboxService(app_conn_factory)
    first_claim = service._claim_dispatch_jobs(
        scope_a, include_failed=False, worker_id="worker-a", lease_seconds=-1
    )
    second_claim = service._claim_dispatch_jobs(
        scope_a, include_failed=False, worker_id="worker-b", lease_seconds=300
    )
    assert len(first_claim) == len(second_claim) == 1
    assert first_claim[0]["attempts"] == 1
    assert second_claim[0]["attempts"] == 2

    dispatcher.record_final_result(
        first_claim[0], "dispatched", "provider:stale-result", None
    )
    assert _result_rows(pg_admin, tenant_id, call.tool_call_id) == []

    assert service._dispatch_claimed(second_claim[0], dispatcher, scope_a) == 1
    rows = _result_rows(pg_admin, tenant_id, call.tool_call_id)
    assert len(rows) == 1
    assert rows[0]["result_ref"] == "provider:notify-result-1"
    assert rows[0]["result_ref"] != "provider:stale-result"


def test_loaded_authority_cannot_finalize_when_result_snapshot_reload_fails(
    seed_tenants, app_conn_factory, pg_admin, scope_a
):
    tenant_id = seed_tenants["tenant_a"]
    call, gateway, healthy = _direct_notify_outbox(
        tenant_id=tenant_id,
        store_id=seed_tenants["store_a"],
        app_conn_factory=app_conn_factory,
        scope=scope_a,
    )
    provider_calls = 0

    def provider(*_args):
        nonlocal provider_calls
        provider_calls += 1
        return "provider:effect-completed"

    dispatcher = AuthorizedOutboxDispatcher(
        _FinalReloadUnavailable(healthy.loader),  # type: ignore[arg-type]
        _UnusedSandbox(gateway),  # type: ignore[arg-type]
        gateway,
        provider,
    )

    with pytest.raises(PermanentDispatchError, match="artifact disappeared"):
        OutboxService(app_conn_factory).dispatch(scope_a, dispatcher)

    row = pg_admin.execute(
        "SELECT status,attempts,lease_owner FROM outbox "
        "WHERE tenant_id=%s AND idempotency_key=%s",
        (tenant_id, f"act:{call.identity.run_id}"),
    ).fetchone()
    assert row["status"] == "leased"
    assert row["attempts"] == 1
    assert row["lease_owner"] == "outbox-worker"
    assert provider_calls == 1
    assert _result_rows(pg_admin, tenant_id, call.tool_call_id) == []


@pytest.mark.parametrize(
    "failure", ["permanent", "retry_exhausted", "mcp_retry_exhausted"]
)
def test_async_tool_records_one_final_failure_not_transient_attempts(
    failure, seed_tenants, app_conn_factory, pg_admin, scope_a
):
    tenant_id = seed_tenants["tenant_a"]
    call, gateway, dispatcher = _direct_notify_outbox(
        tenant_id=tenant_id,
        store_id=seed_tenants["store_a"],
        app_conn_factory=app_conn_factory,
        scope=scope_a,
    )

    if failure == "permanent":
        dispatcher = AuthorizedOutboxDispatcher(
            dispatcher.loader,
            _UnusedSandbox(gateway),  # type: ignore[arg-type]
            gateway,
            lambda *_: (_ for _ in ()).throw(PermanentDispatchError("provider rejected")),
        )
        assert OutboxService(app_conn_factory).dispatch(scope_a, dispatcher) == 0
    elif failure == "retry_exhausted":
        dispatcher = AuthorizedOutboxDispatcher(
            dispatcher.loader,
            _UnusedSandbox(gateway),  # type: ignore[arg-type]
            gateway,
            lambda *_: (_ for _ in ()).throw(RetryableDispatchError("temporary")),
        )
        service = OutboxService(app_conn_factory)
        assert service.dispatch(scope_a, dispatcher) == 0
        assert _result_rows(pg_admin, tenant_id, call.tool_call_id) == []
        assert service.dispatch(scope_a, dispatcher, include_failed=True) == 0
        assert _result_rows(pg_admin, tenant_id, call.tool_call_id) == []
        assert service.dispatch(scope_a, dispatcher, include_failed=True) == 0
    else:
        mcp = _RetryingMCP()
        dispatcher = AuthorizedOutboxDispatcher(
            dispatcher.loader,
            _UnusedSandbox(gateway),  # type: ignore[arg-type]
            gateway,
            lambda *_: pytest.fail("MCP must not use the generic relay"),
            mcp,  # type: ignore[arg-type]
            gateway,
        )
        service = OutboxService(app_conn_factory)
        for attempt in range(3):
            assert service.dispatch(
                scope_a, dispatcher, include_failed=attempt > 0
            ) == 0
            if attempt < 2:
                assert _result_rows(pg_admin, tenant_id, call.tool_call_id) == []
        assert mcp.calls == 3

    rows = _result_rows(pg_admin, tenant_id, call.tool_call_id)
    assert len(rows) == 1
    assert rows[0]["success"] == "False"
    assert rows[0]["error_digest"]
