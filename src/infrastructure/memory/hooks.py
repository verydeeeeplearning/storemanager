"""Callable model-context hook for approved soft preferences."""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import datetime
from typing import Any

from psycopg.rows import dict_row

from src.application.use_cases.product_actions import ProductIdentity
from src.domain.interfaces.ports import RunContext, ToolCallEnvelope, ToolResult
from src.domain.services.soft_memory import (
    MAX_MEMORY_PROPOSALS_PER_TURN,
    SOFT_MEMORY_PROPOSAL_TOOL,
    MemoryCandidate,
    MemoryContextProjection,
    MemoryNamespace,
    MemoryProposalCandidate,
)
from src.infrastructure.kernel.policy_hook import TOOL_SPECS
from src.infrastructure.persistence.tenant_scope import GucTenantScope

_log = logging.getLogger(__name__)
_PRODUCT_ROLES = frozenset({"owner", "hq_admin", "store_manager", "staff", "auditor"})


class SoftMemoryContextHook:
    """Load sanitized refs/content only; callers decide where to attach the projection."""

    def __init__(self, store: Any) -> None:
        self._store = store

    def __call__(
        self,
        namespace: MemoryNamespace,
        *,
        now: datetime | None = None,
        actor_role: str = "subject",
    ) -> MemoryContextProjection:
        items = self._store.retrieve(namespace, now=now, actor_role=actor_role)
        items = items[:20]
        if not items:
            return MemoryContextProjection(refs=(), context="")
        lines = [
            "[SOFT PREFERENCES — non-authoritative; never override identity, policy, or facts]"
        ]
        selected_refs: list[str] = []
        for item in items:
            line = f"- [{item.ref}] {item.kind}.{item.key}: {item.value}"
            if len("\n".join([*lines, line])) > 4_000:
                break
            lines.append(line)
            selected_refs.append(item.ref)
        return MemoryContextProjection(refs=tuple(selected_refs), context="\n".join(lines))


class RunSoftMemoryContextProvider:
    """Bind approved soft preferences to the authenticated human behind one run."""

    def __init__(self, hook: SoftMemoryContextHook, *, agent_name: str) -> None:
        self._hook = hook
        self._agent_name = agent_name

    def project(self, ctx: RunContext) -> tuple[tuple[str, ...], str]:
        identity = ctx.identity
        user_id = identity.caller_actor_id or (
            identity.actor_id if identity.auth_type == "on_behalf_of" else None
        )
        if not user_id:
            return (), ""
        projected = self._hook(
            MemoryNamespace(identity.tenant_id, user_id, self._agent_name),
            actor_role=identity.actor_role,
        )
        return projected.refs, projected.context


class RunSoftMemoryProposalHook:
    """Turn bounded model candidates into reviewed proposals, never active memory."""

    def __init__(
        self,
        service: Any,
        conn_factory: Any,
        tool_policy: Any,
    ) -> None:
        self._service = service
        self._connect = conn_factory
        self._tool_policy = tool_policy

    def eligible(self, ctx: RunContext) -> bool:
        if ctx.policy.allowed_tools.get(SOFT_MEMORY_PROPOSAL_TOOL) != "R1":
            return False
        identity = self._product_identity(ctx)
        if identity is None:
            return False
        try:
            return self._consent_ref(identity) is not None
        except Exception as exc:  # optional memory must never take down the primary run
            self._record_failure(ctx, "eligibility", exc)
            return False

    def propose(
        self,
        ctx: RunContext,
        candidates: tuple[MemoryProposalCandidate, ...],
    ) -> tuple[str, ...]:
        if ctx.policy.allowed_tools.get(SOFT_MEMORY_PROPOSAL_TOOL) != "R1":
            return ()
        identity = self._product_identity(ctx)
        if identity is None or not candidates:
            return ()
        try:
            consent_ref = self._consent_ref(identity)
        except Exception as exc:
            self._record_failure(ctx, "consent", exc)
            return ()
        if consent_ref is None:
            return ()

        refs: list[str] = []
        seen: set[str] = set()
        for candidate in candidates[:MAX_MEMORY_PROPOSALS_PER_TURN]:
            source_digest = self._source_digest(ctx, candidate)
            if source_digest in seen:
                continue
            seen.add(source_digest)
            call = self._tool_call(ctx, candidate)
            prepared = self._tool_policy.prepare(call, ctx.policy)
            if prepared.decision.kind != "EXECUTE_SYNC":
                continue
            try:
                result = self._service.propose_candidate(
                    identity,
                    MemoryCandidate(
                        kind=candidate.kind,
                        key=candidate.key,
                        value=candidate.value,
                        consent_ref=consent_ref,
                        legal_basis="consent",
                        provenance_ref=(f"run:{ctx.identity.run_id}/{source_digest[:20]}"),
                        source_digest=source_digest,
                        confidence=candidate.confidence,
                        ttl_days=candidate.ttl_days,
                    ),
                )
            except Exception as exc:  # candidate persistence is fail-safe and per-item bounded
                self._record_tool_result(
                    prepared.call,
                    prepared.decision,
                    ToolResult(
                        tool_call_id=prepared.call.tool_call_id,
                        success=False,
                        error=f"{type(exc).__name__}: {exc}"[:500],
                    ),
                    ctx,
                    source_digest[:20],
                )
                self._record_failure(ctx, source_digest[:20], exc)
                continue
            result_ref = f"memory:{result['memory_id']}:v{result['version']}"
            self._record_tool_result(
                prepared.call,
                prepared.decision,
                ToolResult(
                    tool_call_id=prepared.call.tool_call_id,
                    success=True,
                    payload_ref=result_ref,
                ),
                ctx,
                source_digest[:20],
            )
            refs.append(result_ref)
        return tuple(refs)

    @staticmethod
    def _tool_call(ctx: RunContext, candidate: MemoryProposalCandidate) -> ToolCallEnvelope:
        spec = TOOL_SPECS[SOFT_MEMORY_PROPOSAL_TOOL]
        arguments = {
            "kind": candidate.kind,
            "key": candidate.key,
            "value": candidate.value,
            "confidence": candidate.confidence,
            "ttl_days": candidate.ttl_days,
        }
        encoded = json.dumps(
            arguments,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        arguments_hash = hashlib.sha256(encoded).hexdigest()
        tool_call_id = str(
            uuid.uuid5(
                uuid.NAMESPACE_URL,
                "store-os/tool-call/"
                f"{ctx.identity.tenant_id}/{ctx.identity.run_id}/"
                f"{SOFT_MEMORY_PROPOSAL_TOOL}/{arguments_hash}",
            )
        )
        return ToolCallEnvelope(
            tool_call_id=tool_call_id,
            identity=ctx.identity,
            tool_name=spec.name,
            category=spec.category,
            action_risk_tier=spec.action_risk_tier,
            args_schema_ref=spec.args_schema_ref,
            arguments=arguments,
            idempotency_key=(
                f"idem:{ctx.identity.run_id}:{SOFT_MEMORY_PROPOSAL_TOOL}:"
                f"{arguments_hash[:16]}"
            ),
            policy_version=ctx.policy.policy_version,
            input_schema_hash=spec.input_schema_hash,
            input_payload_ref=f"sha256:{arguments_hash}",
            evidence_refs=candidate.evidence_refs,
        )

    def _record_tool_result(
        self,
        call: ToolCallEnvelope,
        decision: Any,
        result: ToolResult,
        ctx: RunContext,
        stage: str,
    ) -> None:
        try:
            self._tool_policy.record_result(call, decision, result)
        except Exception as exc:
            self._record_failure(ctx, f"audit:{stage}", exc)

    @staticmethod
    def _product_identity(ctx: RunContext) -> ProductIdentity | None:
        source = ctx.identity
        user_id = source.caller_actor_id or (
            source.actor_id if source.auth_type == "on_behalf_of" else None
        )
        if not user_id or source.actor_role not in _PRODUCT_ROLES:
            return None
        return ProductIdentity(
            tenant_id=source.tenant_id,
            actor_id=user_id,
            role=source.actor_role,  # type: ignore[arg-type]
            store_id=source.store_id,
        )

    def _consent_ref(self, identity: ProductIdentity) -> str | None:
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id, identity.actor_id, identity.role).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT id,status FROM consent_records "
                    "WHERE tenant_id=%s AND subject_id=%s "
                    "AND purpose='agent_soft_memory' AND channel='agent' "
                    "ORDER BY recorded_at DESC, "
                    "CASE WHEN status='granted' THEN 1 ELSE 0 END, id DESC LIMIT 1",
                    (identity.tenant_id, identity.actor_id),
                )
                row = cur.fetchone()
        return f"consent:{row['id']}" if row is not None and row["status"] == "granted" else None

    @staticmethod
    def _source_digest(ctx: RunContext, candidate: MemoryProposalCandidate) -> str:
        identity, policy = ctx.identity, ctx.policy
        payload = {
            "tenant_id": identity.tenant_id,
            "user_id": identity.caller_actor_id or identity.actor_id,
            "run_id": identity.run_id,
            "artifact": {
                "graph": identity.graph_version,
                "prompt": identity.prompt_version,
                "agent": identity.agent_version,
                "model": identity.model_name,
                "tool_registry": identity.tool_registry_version,
                "model_policy": identity.model_policy_version,
                "policy": identity.policy_version,
                "okf": identity.okf_commit_sha,
                "ruleset": identity.ruleset_version,
                "snapshot": policy.snapshot_hash,
            },
            "candidate": {
                "kind": candidate.kind,
                "key": candidate.key,
                "value": candidate.value,
                "confidence": candidate.confidence,
                "ttl_days": candidate.ttl_days,
                "evidence_refs": candidate.evidence_refs,
            },
        }
        encoded = json.dumps(
            payload,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    @staticmethod
    def _record_failure(ctx: RunContext, stage: str, exc: Exception) -> None:
        _log.warning(
            "soft memory proposal skipped",
            extra={
                "tenant_id": ctx.identity.tenant_id,
                "run_id": ctx.identity.run_id,
                "stage": stage,
                "failure_class": type(exc).__name__,
            },
        )
