"""Policy-bound NotifyPort wrapper.

Application use cases still depend only on NotifyPort. Production composition
can inject this wrapper so every notification is represented as a notify_send
ToolCallEnvelope before direct delivery or outbox enqueue.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from src.domain.interfaces.ports import (
    ActionRiskTier,
    DeliveryResult,
    NotifyPort,
    PolicySnapshot,
    RuntimeIdentity,
    TenantScope,
    ToolCallEnvelope,
    ToolPolicyGateway,
    ToolRegistryPort,
    ToolResult,
)


def _target_id(target: Any) -> str:
    if isinstance(target, Mapping):
        return str(target.get("id") or target.get("user_id") or "")
    return str(getattr(target, "id", target))


def _message_type(message: Any) -> str:
    if isinstance(message, Mapping):
        return str(message.get("type") or "message")
    return type(message).__name__


def _stable_hash(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _delivered_success(status: str) -> bool:
    return status in {"delivered", "queued", "skipped_opt_out"}


@dataclass
class PolicyBoundNotifyPort:
    """NotifyPort that gates each send through ToolPolicyGateway.

    Channels default to R3 so they enqueue to outbox unless the caller
    explicitly classifies a channel as sync-safe via channel_risk_tiers.
    """

    inner: NotifyPort
    tool_policy: ToolPolicyGateway
    tool_registry: ToolRegistryPort
    policy: PolicySnapshot
    identity: RuntimeIdentity
    outbox: Any | None = None
    scope: TenantScope | None = None
    channel_risk_tiers: Mapping[str, ActionRiskTier] = field(default_factory=dict)

    def send(self, target: Any, message: Any, channel: str) -> DeliveryResult:
        target_id = _target_id(target)
        message_type = _message_type(message)
        payload_ref = f"payload:notify:{_stable_hash({'t': target, 'm': message, 'c': channel})}"
        idempotency_key = (
            f"notify:{self.identity.tenant_id}:{target_id}:{channel}:"
            f"{_stable_hash(message)}"
        )
        requested_tier = self.channel_risk_tiers.get(channel, ActionRiskTier.R3)
        tool_name = (
            "notify_in_app"
            if requested_tier in {ActionRiskTier.R0, ActionRiskTier.R1, ActionRiskTier.R2}
            else "notify_send"
        )
        spec = self.tool_registry.resolve(tool_name, "")
        if spec is None:
            return DeliveryResult(
                status="failed",
                channel=channel,
                target_id=target_id,
                detail=f"canonical notify tool unavailable: {tool_name}",
            )
        call = ToolCallEnvelope(
            tool_call_id=f"notify:{_stable_hash([self.identity.run_id, idempotency_key])[:16]}",
            identity=self.identity,
            tool_name=spec.name,
            category=spec.category,
            action_risk_tier=spec.action_risk_tier,
            args_schema_ref=spec.args_schema_ref,
            arguments={
                "target_id": target_id,
                "channel": channel,
                "message_type": message_type,
            },
            idempotency_key=idempotency_key,
            policy_version=self.policy.policy_version,
            input_schema_hash=spec.input_schema_hash,
            input_payload_ref=payload_ref,
        )
        prepared = self.tool_policy.prepare(call, self.policy)
        call = prepared.call
        decision = prepared.decision
        if decision.kind == "DENY":
            return DeliveryResult(
                status="failed", channel=channel, target_id=target_id, detail=decision.reason
            )
        if decision.kind == "EXECUTE_SYNC":
            try:
                result = self.inner.send(target, message, channel)
            except Exception as exc:
                try:
                    self.tool_policy.record_result(
                        call,
                        decision,
                        ToolResult(
                            tool_call_id=call.tool_call_id,
                            success=False,
                            error=f"{type(exc).__name__}: {exc}"[:500],
                        ),
                    )
                except Exception as audit_exc:
                    exc.add_note(f"tool result audit failed: {type(audit_exc).__name__}")
                raise
            self.tool_policy.record_result(
                call,
                decision,
                ToolResult(
                    tool_call_id=call.tool_call_id,
                    success=_delivered_success(result.status),
                    payload_ref=result.detail,
                    error=None if _delivered_success(result.status) else result.detail,
                ),
            )
            return result
        if decision.kind == "ENQUEUE_OUTBOX_AFTER_APPROVAL":
            if self.outbox is None or self.scope is None:
                return DeliveryResult(
                    status="failed",
                    channel=channel,
                    target_id=target_id,
                    detail="outbox/scope required for notify_send enqueue",
                )
            outbox_id = self.outbox.enqueue(
                idempotency_key=idempotency_key,
                job_type="notify_send",
                payload_ref=payload_ref,
                scope=self.scope,
            )
            return DeliveryResult(
                status="queued",
                channel=channel,
                target_id=target_id,
                detail=str(outbox_id or "duplicate"),
            )
        return DeliveryResult(
            status="failed",
            channel=channel,
            target_id=target_id,
            detail=f"unsupported notify policy decision: {decision.kind}",
        )
