"""Approval-linked outbox dispatch for privileged remote sandbox execution."""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from psycopg.rows import dict_row

from src.domain.interfaces.ports import RunContext, ToolCallEnvelope, ToolDecision
from src.infrastructure.kernel.policy_hook import (
    StaticToolPolicyGateway,
    ToolPolicyViolation,
)
from src.infrastructure.outbox.worker import (
    PermanentDispatchError,
    _call_dispatcher,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.artifacts import RuntimeArtifactResolver
from src.infrastructure.runtime.tool_call_store import PostgresToolAuthorizationStore
from src.infrastructure.sandbox.tool_executor import SandboxToolExecutor


@dataclass(frozen=True)
class AuthorizedSandboxCall:
    call: ToolCallEnvelope
    decision: ToolDecision
    context: RunContext
    scope: Any


@dataclass(frozen=True)
class PostgresAuthorizedSandboxLoader:
    """Rebuild sandbox authority only from one currently leased outbox envelope."""

    conn_factory: Any
    context_resolver: Any
    authorization_store: PostgresToolAuthorizationStore
    artifact_resolver: RuntimeArtifactResolver | None = None

    def __call__(
        self,
        payload_ref: str,
        idempotency_key: str,
        tenant_id: str,
    ) -> AuthorizedSandboxCall | None:
        scope: Any = GucTenantScope(tenant_id)
        with self.conn_factory() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    SELECT o.job_type, o.approval_request_id,
                           a.run_id, a.status AS approval_status,
                           a.payload_ref AS approval_payload_ref,
                           a.payload_hash, a.outbox_job_type,
                           a.outbox_idempotency_key,
                           r.status AS run_status,
                           EXISTS (
                             SELECT 1 FROM graph_resumes gr
                             WHERE gr.tenant_id = o.tenant_id
                               AND gr.approval_request_id = o.approval_request_id
                               AND gr.consumed_at IS NOT NULL
                           ) AS resume_consumed
                    FROM outbox o
                    LEFT JOIN approval_requests a
                      ON a.tenant_id = o.tenant_id
                     AND a.id = o.approval_request_id
                    LEFT JOIN graph_runs r
                      ON r.tenant_id = a.tenant_id
                     AND r.run_id = a.run_id
                    WHERE o.tenant_id = %s
                      AND o.idempotency_key = %s
                      AND o.payload_ref = %s
                      AND o.status = 'leased'
                      AND o.lease_owner IS NOT NULL
                      AND o.lease_expires_at > now()
                    """,
                    (tenant_id, idempotency_key, payload_ref),
                )
                row = cur.fetchone()
        if row is None:
            raise PermanentDispatchError("outbox_envelope_not_actively_leased")
        if row["job_type"] != "sandbox_execute":
            return None
        payload_hash = hashlib.sha256(payload_ref.encode()).hexdigest()
        if (
            row["approval_request_id"] is None
            or row["approval_status"] != "approved"
            or row["approval_payload_ref"] != payload_ref
            or not isinstance(row["payload_hash"], str)
            or not hmac.compare_digest(row["payload_hash"], payload_hash)
            or row["outbox_job_type"] != "sandbox_execute"
            or row["outbox_idempotency_key"] != idempotency_key
            or row["run_status"] != "completed"
            or row["resume_consumed"] is not True
            or row["run_id"] is None
        ):
            raise PermanentDispatchError("sandbox_outbox_approval_binding_invalid")
        try:
            context = self.context_resolver.resolve(str(row["run_id"]), scope)
        except (KeyError, PermissionError, RuntimeError, TypeError, ValueError) as exc:
            raise PermanentDispatchError("sandbox_tool_authorization_invalid") from exc
        if self.artifact_resolver is None or not self.artifact_resolver.identity_available(
            context.capability, context.identity
        ):
            raise PermanentDispatchError("sandbox_runtime_artifact_unavailable")
        try:
            stored = self.authorization_store.load(payload_ref, context, scope)
        except (KeyError, PermissionError, RuntimeError, TypeError, ValueError) as exc:
            raise PermanentDispatchError("sandbox_tool_authorization_invalid") from exc
        return AuthorizedSandboxCall(stored.call, stored.decision, context, scope)


@dataclass(frozen=True)
class AuthorizedOutboxDispatcher:
    """Special-case sandbox jobs; relay every other leased outbox job over HTTPS."""

    loader: Callable[[str, str, str], AuthorizedSandboxCall | None]
    sandbox_executor: SandboxToolExecutor
    gateway: StaticToolPolicyGateway
    fallback: Callable[..., str]

    def __post_init__(self) -> None:
        if self.sandbox_executor.gateway is not self.gateway:
            raise ValueError("sandbox execution and result audit must share one policy gateway")

    def __call__(self, payload_ref: str, idempotency_key: str, tenant_id: str) -> str:
        authorized = self.loader(payload_ref, idempotency_key, tenant_id)
        if authorized is None:
            return _call_dispatcher(self.fallback, payload_ref, idempotency_key, tenant_id)
        call, decision = authorized.call, authorized.decision
        if (
            call.tool_name != "sandbox_execute"
            or call.category != "commit"
        ):
            raise PermanentDispatchError("sandbox_outbox_tool_binding_invalid")
        result = self.sandbox_executor.execute(
            call,
            decision,
            authorized.context,
            authorized.scope,
        )
        try:
            self.gateway.record_result(call, decision, result)
        except ToolPolicyViolation as exc:
            raise PermanentDispatchError("sandbox_authorization_receipt_invalid") from exc
        if not result.success or not result.payload_ref:
            raise PermanentDispatchError(result.error or "sandbox_execution_failed")
        return result.payload_ref
