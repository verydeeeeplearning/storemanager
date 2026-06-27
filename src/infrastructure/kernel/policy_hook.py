"""All-Tool ToolPolicyGateway — 모든 R0~R4 tool call의 단일 정책 경계 (PLAN_27 Task 2).

deepagents `permissions=`는 파일시스템 전용이라(진단 §A-4) 권한 검사를 자체 구현한다.
모든 tool call은 ToolCallEnvelope로 표현되어 authorize를 통과해야 하며(우회 시 DENY),
read/context도 schema·tenant policy·sanitizer·audit를 거친다. 결과는 record_result로 감사한다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from src.domain.interfaces.ports import (
    ActionRiskTier,
    PolicySnapshot,
    ToolCallEnvelope,
    ToolDecision,
    ToolResult,
)

DecisionKind = Literal[
    "DENY", "EXECUTE_SYNC", "STAGE_AND_INTERRUPT", "ENQUEUE_OUTBOX_AFTER_APPROVAL", "DEGRADE"
]

# category → 기본 decision kind. commit/notify는 risk tier로 추가 분기.
_SYNC_CATEGORIES = {"read", "context", "driver", "domain"}
_HIGH_RISK = {ActionRiskTier.R3, ActionRiskTier.R4}


class ToolPolicyViolation(Exception):
    """gateway 우회 또는 정책 위반."""


@dataclass
class StaticToolPolicyGateway:
    """Phase 1 static ToolPolicyGateway 구현 — in-memory audit."""

    audit: list[dict[str, str]] = field(default_factory=list)
    _decisions: dict[str, ToolDecision] = field(default_factory=dict)

    def authorize(self, call: ToolCallEnvelope, policy: PolicySnapshot) -> ToolDecision:
        # 1) 필수 계약 필드 — 누락은 fail-closed DENY.
        if not call.tool_name or not call.args_schema_ref:
            return self._deny(call, "missing tool_name/args_schema_ref (schema 검증 불가)")
        if call.action_risk_tier is None:
            return self._deny(call, "missing action_risk_tier")
        # 2) tenant 정책 allowlist — 미등록 tool은 우회로 간주, DENY.
        if call.tool_name not in policy.allowed_tools:
            return self._deny(call, f"tool {call.tool_name} not in tenant allowlist")
        # 3) commit은 idempotency_key 필수(중복 side-effect 방지).
        if call.category == "commit" and not call.idempotency_key:
            return self._deny(call, "commit requires idempotency_key")

        kind = self._decide_kind(call.category, call.action_risk_tier)
        decision = ToolDecision(
            kind=kind,
            reason=f"{call.category}/{call.action_risk_tier.value} authorized",
            required_approval_role="tenant"
            if kind in ("STAGE_AND_INTERRUPT", "ENQUEUE_OUTBOX_AFTER_APPROVAL")
            else None,
            audit_ref=f"audit:{call.tool_call_id}",
            rate_limit_key=f"{call.identity.tenant_id}:{call.tool_name}",
            sanitizer_policy_ref=f"sanitize:{call.category}",
            output_schema_hash=call.input_schema_hash,
        )
        self._decisions[call.tool_call_id] = decision
        self.audit.append({"event": "authorize", "call": call.tool_call_id, "kind": kind})
        return decision

    def record_result(self, call_id: str, result: ToolResult) -> None:
        if call_id not in self._decisions:
            # authorize를 거치지 않은 결과는 우회 → 거부.
            raise ToolPolicyViolation(f"record_result without authorize: {call_id}")
        self.audit.append(
            {
                "event": "record_result",
                "call": call_id,
                "success": str(result.success),
            }
        )

    @staticmethod
    def _decide_kind(category: str, tier: ActionRiskTier) -> DecisionKind:
        if category in _SYNC_CATEGORIES:
            return "EXECUTE_SYNC"
        if category == "propose":
            return "STAGE_AND_INTERRUPT"
        if category == "commit":
            return "ENQUEUE_OUTBOX_AFTER_APPROVAL"
        if category == "notify":
            # R3+ (예: 카카오 알림톡)은 승인 후 outbox, 그 외(인앱)는 즉시.
            return "ENQUEUE_OUTBOX_AFTER_APPROVAL" if tier in _HIGH_RISK else "EXECUTE_SYNC"
        # 알 수 없는 category(닫힌 Literal 우회 시) → fail-closed DENY(EXECUTE_SYNC fail-open 금지).
        return "DENY"

    def _deny(self, call: ToolCallEnvelope, reason: str) -> ToolDecision:
        self.audit.append({"event": "deny", "call": call.tool_call_id, "reason": reason})
        return ToolDecision(kind="DENY", reason=reason, audit_ref=f"audit:{call.tool_call_id}")
