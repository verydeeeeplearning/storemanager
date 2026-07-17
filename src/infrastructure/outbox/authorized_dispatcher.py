"""Approval-linked outbox dispatch for privileged remote sandbox execution."""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from psycopg.rows import dict_row

from src.domain.interfaces.ports import RunContext, ToolCallEnvelope, ToolDecision, ToolResult
from src.infrastructure.kernel.policy_hook import (
    StaticToolPolicyGateway,
    ToolPolicyViolation,
)
from src.infrastructure.outbox.worker import (
    DeferredDispatchError,
    PermanentDispatchError,
    RetryableDispatchError,
    _call_dispatcher,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope
from src.infrastructure.runtime.artifacts import RuntimeArtifactResolver
from src.infrastructure.runtime.tool_call_store import PostgresToolAuthorizationStore
from src.infrastructure.sandbox.remote import SandboxRetryableError
from src.infrastructure.sandbox.tool_executor import SandboxToolExecutor

_AUTHORIZED_GENERATION_MARKER = "__storeos_authorized_tool_generation__"


def _job_generation(job: dict[str, Any]) -> tuple[str, str, str, str, int] | None:
    lease_owner = job.get("lease_owner")
    attempts = job.get("attempts")
    if not isinstance(lease_owner, str) or not lease_owner or type(attempts) is not int:
        return None
    return (
        str(job.get("tenant_id") or ""),
        str(job.get("payload_ref") or ""),
        str(job.get("idempotency_key") or ""),
        lease_owner,
        attempts,
    )


@dataclass(frozen=True)
class AuthorizedSandboxCall:
    call: ToolCallEnvelope
    decision: ToolDecision
    context: RunContext
    scope: Any


@dataclass(frozen=True)
class PostgresAuthorizedSandboxLoader:
    """Rebuild one tool authority from a currently leased outbox envelope.

    Legacy/non-tool outbox rows return ``None``.  Tool-backed rows are recognized
    only by an exact immutable ``agent_tool_authorizations.authorization_ref``;
    an untrusted job type or string prefix is never sufficient authority.
    """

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
        return self._load(
            payload_ref,
            idempotency_key,
            tenant_id,
            lease_owner=None,
            attempts=None,
            require_unexpired=True,
        )

    def load_claimed(
        self,
        job: dict[str, Any],
        *,
        require_unexpired: bool,
    ) -> AuthorizedSandboxCall | None:
        """Rebuild authority for the exact lease generation owned by one worker."""

        lease_owner = job.get("lease_owner")
        attempts = job.get("attempts")
        if not isinstance(lease_owner, str) or not lease_owner or type(attempts) is not int:
            raise PermanentDispatchError("outbox_lease_identity_invalid")
        return self._load(
            str(job["payload_ref"]),
            str(job["idempotency_key"]),
            str(job["tenant_id"]),
            lease_owner=lease_owner,
            attempts=attempts,
            require_unexpired=require_unexpired,
        )

    def _load(
        self,
        payload_ref: str,
        idempotency_key: str,
        tenant_id: str,
        *,
        lease_owner: str | None,
        attempts: int | None,
        require_unexpired: bool,
    ) -> AuthorizedSandboxCall | None:
        scope: Any = GucTenantScope(tenant_id)
        with self.conn_factory() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    SELECT o.job_type, o.approval_request_id,
                           auth.run_id AS authorization_run_id,
                           auth.tool_call_id AS authorization_tool_call_id,
                           a.run_id AS approval_run_id,
                           a.tool_call_id AS approval_tool_call_id,
                           a.status AS approval_status,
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
                    LEFT JOIN agent_tool_authorizations auth
                      ON auth.tenant_id = o.tenant_id
                     AND auth.authorization_ref = o.payload_ref
                    LEFT JOIN graph_runs r
                      ON r.tenant_id = o.tenant_id
                     AND r.run_id = COALESCE(a.run_id, auth.run_id)
                    WHERE o.tenant_id = %s
                      AND o.idempotency_key = %s
                      AND o.payload_ref = %s
                      AND o.status = 'leased'
                      AND o.lease_owner IS NOT NULL
                      AND (%s::text IS NULL OR o.lease_owner = %s)
                      AND (%s::integer IS NULL OR o.attempts = %s)
                      AND (NOT %s::boolean OR o.lease_expires_at > now())
                    """,
                    (
                        tenant_id,
                        idempotency_key,
                        payload_ref,
                        lease_owner,
                        lease_owner,
                        attempts,
                        attempts,
                        require_unexpired,
                    ),
                )
                row = cur.fetchone()
        if row is None:
            raise PermanentDispatchError("outbox_envelope_not_actively_leased")
        if row["authorization_run_id"] is None:
            if row["job_type"] == "sandbox_execute":
                raise PermanentDispatchError("sandbox_tool_authorization_invalid")
            return None
        run_id = str(row["authorization_run_id"])
        if row["run_status"] != "completed":
            raise PermanentDispatchError("tool_outbox_run_not_terminal")
        if row["approval_request_id"] is not None:
            payload_hash = hashlib.sha256(payload_ref.encode()).hexdigest()
            if (
                row["approval_status"] != "approved"
                or row["approval_payload_ref"] != payload_ref
                or not isinstance(row["payload_hash"], str)
                or not hmac.compare_digest(row["payload_hash"], payload_hash)
                or row["outbox_job_type"] != row["job_type"]
                or row["outbox_idempotency_key"] != idempotency_key
                or row["resume_consumed"] is not True
                or str(row["approval_run_id"]) != run_id
                or str(row["authorization_tool_call_id"])
                != str(row.get("approval_tool_call_id") or "")
            ):
                raise PermanentDispatchError("tool_outbox_approval_binding_invalid")
        elif idempotency_key != f"act:{run_id}":
            raise PermanentDispatchError("tool_outbox_direct_binding_invalid")
        try:
            context = self.context_resolver.resolve(run_id, scope)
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
        if stored.call.category not in {"notify", "commit", "propose"}:
            raise PermanentDispatchError("tool_outbox_category_invalid")
        if row["approval_request_id"] is None:
            if stored.decision.kind != "EXECUTE_SYNC" or stored.call.category != "notify":
                raise PermanentDispatchError("tool_outbox_direct_decision_invalid")
        elif stored.decision.kind not in {
            "STAGE_AND_INTERRUPT",
            "ENQUEUE_OUTBOX_AFTER_APPROVAL",
        }:
            raise PermanentDispatchError("tool_outbox_approval_decision_invalid")
        return AuthorizedSandboxCall(stored.call, stored.decision, context, scope)


@dataclass(frozen=True)
class AuthorizedOutboxDispatcher:
    """Execute frozen MCP/sandbox authority; relay legacy non-tool jobs over HTTPS."""

    loader: Callable[[str, str, str], AuthorizedSandboxCall | None]
    sandbox_executor: SandboxToolExecutor
    gateway: StaticToolPolicyGateway
    fallback: Callable[..., str]
    mcp_executor: Any | None = None
    mcp_gateway: StaticToolPolicyGateway | None = None

    def __post_init__(self) -> None:
        if self.sandbox_executor.gateway is not self.gateway:
            raise ValueError("sandbox execution and result audit must share one policy gateway")
        if (self.mcp_executor is None) != (self.mcp_gateway is None):
            raise ValueError("MCP execution and policy gateway must be configured together")
        if (
            self.mcp_executor is not None
            and getattr(self.mcp_executor, "runtime", None) is not None
            and self.mcp_executor.runtime.gateway is not self.mcp_gateway
        ):
            raise ValueError("MCP execution and result audit must share one policy gateway")

    def _policy_owner(self, tool_name: str) -> StaticToolPolicyGateway:
        if self.mcp_executor is not None and tool_name in tuple(self.mcp_executor.tool_names):
            assert self.mcp_gateway is not None
            return self.mcp_gateway
        return self.gateway

    def __call__(self, payload_ref: str, idempotency_key: str, tenant_id: str) -> str:
        authorized = self.loader(payload_ref, idempotency_key, tenant_id)
        return self._dispatch_authorized(authorized, payload_ref, idempotency_key, tenant_id)

    def dispatch_claimed(self, job: dict[str, Any]) -> str:
        """Dispatch only while owning the exact unexpired lease generation."""

        load_claimed = getattr(self.loader, "load_claimed", None)
        authorized = (
            load_claimed(job, require_unexpired=True)
            if callable(load_claimed)
            else self.loader(
                str(job["payload_ref"]),
                str(job["idempotency_key"]),
                str(job["tenant_id"]),
            )
        )
        if authorized is not None:
            generation = _job_generation(job)
            if generation is None:
                raise PermanentDispatchError("outbox_lease_identity_invalid")
            # This marker never crosses a persistence or provider boundary.  It tells
            # the final-result hook that this exact leased generation already crossed
            # the frozen authority loader and therefore must not finalize without its
            # matching result audit.
            job[_AUTHORIZED_GENERATION_MARKER] = generation
        return self._dispatch_authorized(
            authorized,
            str(job["payload_ref"]),
            str(job["idempotency_key"]),
            str(job["tenant_id"]),
        )

    def _dispatch_authorized(
        self,
        authorized: AuthorizedSandboxCall | None,
        payload_ref: str,
        idempotency_key: str,
        tenant_id: str,
    ) -> str:
        if authorized is None:
            return _call_dispatcher(self.fallback, payload_ref, idempotency_key, tenant_id)
        call, decision = authorized.call, authorized.decision
        owner = self._policy_owner(call.tool_name)
        try:
            owner.verify_authorization(call, decision, authorized.context.policy)
        except ToolPolicyViolation as exc:
            raise PermanentDispatchError("tool_authorization_receipt_invalid") from exc
        if self.mcp_executor is not None and call.tool_name in tuple(self.mcp_executor.tool_names):
            result = self.mcp_executor.execute(
                call,
                decision,
                authorized.context,
                authorized.scope,
            )
            if not result.success or not result.payload_ref:
                error = result.error or "mcp_execution_failed"
                retryable = getattr(self.mcp_executor, "is_retryable_failure", None)
                if callable(retryable) and retryable(call.tool_name, error):
                    raise RetryableDispatchError(error)
                raise PermanentDispatchError(error)
            return result.payload_ref
        if call.tool_name != "sandbox_execute":
            return _call_dispatcher(self.fallback, payload_ref, idempotency_key, tenant_id)
        if call.category != "commit":
            raise PermanentDispatchError("sandbox_outbox_tool_binding_invalid")
        try:
            result = self.sandbox_executor.execute(
                call,
                decision,
                authorized.context,
                authorized.scope,
            )
        except SandboxRetryableError as exc:
            if not exc.consume_attempt:
                raise DeferredDispatchError(
                    str(exc)[:120] or "sandbox_reconciliation_pending",
                    retry_after=exc.retry_after or datetime.now(UTC) + timedelta(seconds=1),
                ) from exc
            raise RetryableDispatchError(str(exc)[:120] or "sandbox_retryable") from exc
        if not result.success or not result.payload_ref:
            raise PermanentDispatchError(result.error or "sandbox_execution_failed")
        return result.payload_ref

    def record_final_result(
        self,
        job: dict[str, Any],
        status: str,
        result_ref: str | None,
        error_code: str | None,
    ) -> None:
        """Close one async authorization after the real terminal dispatch outcome.

        ``RepositoryToolAuditSink`` derives a deterministic row id from the tool
        call and event.  Re-entering this method after a crash is therefore an exact
        replay, while a changed provider result fails closed as an audit collision.
        """

        try:
            load_claimed = getattr(self.loader, "load_claimed", None)
            authorized = (
                load_claimed(job, require_unexpired=False)
                if callable(load_claimed)
                else self.loader(
                    str(job["payload_ref"]),
                    str(job["idempotency_key"]),
                    str(job["tenant_id"]),
                )
            )
        except PermanentDispatchError:
            if (
                job.get(_AUTHORIZED_GENERATION_MARKER) == _job_generation(job)
                or job.get("result_recorded_at") is not None
            ):
                # Authority existed before execution.  Losing the frozen snapshot on
                # result reconstruction must leave the row leased for safe replay;
                # swallowing this would permit an unaudited terminal provider effect.
                # Durable result evidence proves the same thing across a crash: the
                # in-memory marker dies with the worker, so a recovery re-claim would
                # otherwise swallow this and finalize an executed effect with no
                # ToolResult audit at all.
                raise
            # The effect was blocked before a valid authorization could be rebuilt;
            # DENY/invalid-authority paths intentionally have no ToolResult event.
            return
        if authorized is None:
            return
        success = status == "dispatched"
        result = ToolResult(
            tool_call_id=authorized.call.tool_call_id,
            success=success,
            payload_ref=result_ref if success else None,
            error=None if success else (error_code or "async_dispatch_failed"),
        )
        try:
            self._policy_owner(authorized.call.tool_name).record_result(
                authorized.call, authorized.decision, result
            )
        except ToolPolicyViolation as exc:
            raise PermanentDispatchError("tool_result_authorization_invalid") from exc
