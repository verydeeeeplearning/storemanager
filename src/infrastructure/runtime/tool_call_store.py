"""Durable authorization carrier for cross-process LangGraph tool execution."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.domain.interfaces.ports import (
    ActionRiskTier,
    RunContext,
    TenantScope,
    ToolCallEnvelope,
    ToolDecision,
)


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _plain_json(value: Any) -> Any:
    if isinstance(value, dict) or hasattr(value, "items"):
        return {key: _plain_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain_json(item) for item in value]
    return value


def _call_payload(call: ToolCallEnvelope) -> dict[str, Any]:
    return {
        "tool_call_id": call.tool_call_id,
        "tool_name": call.tool_name,
        "category": call.category,
        "risk_tier": call.action_risk_tier.value,
        "args_schema_ref": call.args_schema_ref,
        "arguments": _plain_json(call.arguments),
        "idempotency_key": call.idempotency_key,
        "policy_version": call.policy_version,
        "input_schema_hash": call.input_schema_hash,
        "input_payload_ref": call.input_payload_ref,
        "requested_at": call.requested_at,
        "evidence_refs": list(call.evidence_refs),
    }


def _decision_payload(decision: ToolDecision) -> dict[str, Any]:
    return {
        "kind": decision.kind,
        "reason": decision.reason,
        "preview_ref": decision.preview_ref,
        "required_approval_role": decision.required_approval_role,
        "audit_ref": decision.audit_ref,
        "rate_limit_key": decision.rate_limit_key,
        "sanitizer_policy_ref": decision.sanitizer_policy_ref,
        "output_schema_hash": decision.output_schema_hash,
        "degraded_reason": decision.degraded_reason,
    }


@dataclass(frozen=True)
class StoredToolAuthorization:
    call: ToolCallEnvelope
    decision: ToolDecision


@dataclass(frozen=True)
class PostgresToolAuthorizationStore:
    """Persist one immutable authorized call before its graph checkpoint commits."""

    conn_factory: Any

    def put(
        self,
        call: ToolCallEnvelope,
        decision: ToolDecision,
        ctx: RunContext,
        scope: TenantScope,
    ) -> str:
        if call.identity != ctx.identity or call.identity.tenant_id != scope.tenant_id:
            raise PermissionError("tool authorization identity/scope mismatch")
        if call.policy_version != ctx.policy.policy_version:
            raise PermissionError("tool authorization policy mismatch")
        call_payload = _call_payload(call)
        decision_payload = _decision_payload(decision)
        digest = hashlib.sha256(
            _canonical(
                {
                    "tenant_id": scope.tenant_id,
                    "run_id": ctx.identity.run_id,
                    "policy_snapshot_hash": ctx.policy.snapshot_hash,
                    "call": call_payload,
                    "decision": decision_payload,
                }
            )
        ).hexdigest()
        ref = f"tool-authorization:sha256:{digest}"
        params = {
            "tenant_id": scope.tenant_id,
            "authorization_ref": ref,
            "run_id": ctx.identity.run_id,
            "tool_call_id": call.tool_call_id,
            "capability": ctx.capability,
            "policy_snapshot_hash": ctx.policy.snapshot_hash,
            "graph_version": ctx.identity.graph_version,
            "prompt_version": ctx.identity.prompt_version,
            "agent_version": ctx.identity.agent_version,
            "model_name": ctx.identity.model_name,
            "tool_registry_version": ctx.identity.tool_registry_version,
            "model_policy_version": ctx.identity.model_policy_version,
            "policy_version": ctx.identity.policy_version,
            "call_payload": Jsonb(call_payload),
            "decision_payload": Jsonb(decision_payload),
            "payload_hash": digest,
        }
        with self.conn_factory() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    INSERT INTO agent_tool_authorizations(
                      tenant_id, authorization_ref, run_id, tool_call_id, capability,
                      policy_snapshot_hash, graph_version, prompt_version, agent_version,
                      model_name, tool_registry_version, model_policy_version, policy_version,
                      call_payload, decision_payload, payload_hash
                    ) VALUES (
                      %(tenant_id)s, %(authorization_ref)s, %(run_id)s, %(tool_call_id)s,
                      %(capability)s, %(policy_snapshot_hash)s, %(graph_version)s,
                      %(prompt_version)s, %(agent_version)s, %(model_name)s,
                      %(tool_registry_version)s, %(model_policy_version)s, %(policy_version)s,
                      %(call_payload)s, %(decision_payload)s, %(payload_hash)s
                    ) ON CONFLICT (tenant_id, authorization_ref) DO NOTHING
                    """,
                    params,
                )
                cur.execute(
                    "SELECT * FROM agent_tool_authorizations "
                    "WHERE tenant_id=%s AND authorization_ref=%s",
                    (scope.tenant_id, ref),
                )
                row = cur.fetchone()
        if row is None or any(
            str(row[key]) != str(params[key])
            for key in (
                "run_id",
                "tool_call_id",
                "capability",
                "policy_snapshot_hash",
                "graph_version",
                "prompt_version",
                "agent_version",
                "model_name",
                "tool_registry_version",
                "model_policy_version",
                "policy_version",
                "payload_hash",
            )
        ):
            raise RuntimeError("tool authorization replay changed immutable bindings")
        if row["call_payload"] != call_payload or row["decision_payload"] != decision_payload:
            raise RuntimeError("tool authorization replay changed immutable payload")
        return ref

    def load(
        self,
        authorization_ref: str,
        ctx: RunContext,
        scope: TenantScope,
    ) -> StoredToolAuthorization:
        with self.conn_factory() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT * FROM agent_tool_authorizations "
                    "WHERE tenant_id=%s AND authorization_ref=%s",
                    (scope.tenant_id, authorization_ref),
                )
                row = cur.fetchone()
        if row is None:
            raise KeyError(authorization_ref)
        expected = (
            str(row["tenant_id"]),
            str(row["run_id"]),
            row["capability"],
            row["policy_snapshot_hash"],
            row["graph_version"],
            row["prompt_version"],
            row["agent_version"],
            row["model_name"],
            row["tool_registry_version"],
            row["model_policy_version"],
            row["policy_version"],
        )
        actual = (
            scope.tenant_id,
            ctx.identity.run_id,
            ctx.capability,
            ctx.policy.snapshot_hash,
            ctx.identity.graph_version,
            ctx.identity.prompt_version,
            ctx.identity.agent_version,
            ctx.identity.model_name,
            ctx.identity.tool_registry_version,
            ctx.identity.model_policy_version,
            ctx.identity.policy_version,
        )
        if expected != actual:
            raise PermissionError("stored tool authorization version binding mismatch")
        raw_call = row["call_payload"]
        raw_decision = row["decision_payload"]
        call = ToolCallEnvelope(
            tool_call_id=raw_call["tool_call_id"],
            identity=ctx.identity,
            tool_name=raw_call["tool_name"],
            category=raw_call["category"],
            action_risk_tier=ActionRiskTier(raw_call["risk_tier"]),
            args_schema_ref=raw_call["args_schema_ref"],
            arguments=raw_call["arguments"],
            idempotency_key=raw_call["idempotency_key"],
            policy_version=raw_call["policy_version"],
            input_schema_hash=raw_call.get("input_schema_hash"),
            input_payload_ref=raw_call.get("input_payload_ref"),
            requested_at=raw_call.get("requested_at"),
            evidence_refs=tuple(raw_call.get("evidence_refs", ())),
        )
        decision = ToolDecision(**raw_decision)
        digest = hashlib.sha256(
            _canonical(
                {
                    "tenant_id": scope.tenant_id,
                    "run_id": ctx.identity.run_id,
                    "policy_snapshot_hash": ctx.policy.snapshot_hash,
                    "call": _call_payload(call),
                    "decision": _decision_payload(decision),
                }
            )
        ).hexdigest()
        expected_ref = f"tool-authorization:sha256:{digest}"
        if digest != row["payload_hash"] or authorization_ref != expected_ref:
            raise RuntimeError("stored tool authorization hash mismatch")
        return StoredToolAuthorization(call=call, decision=decision)
