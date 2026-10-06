"""Exact immutable F03 inquiry to shared tool-policy admission; no delivery."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from psycopg.rows import dict_row

from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    ActionRiskTier,
    DecideResult,
    TerminationReason,
    ToolCallEnvelope,
)
from src.domain.services.manager_contact_delivery import INQUIRY_POLICY_TOOL
from src.domain.services.manager_contact_preview import parse_manager_contact_approval_payload


class PostgresContactPreparedDecisionResolver:
    def __init__(
        self, conn_factory: Callable[[], Any], *, owner: Any, tool_policy: Any, registry: Any
    ) -> None:
        self._connect = conn_factory
        self._owner = owner
        self._policy = tool_policy
        self._registry = registry

    def __call__(self, ctx: Any, scope: Any) -> tuple[DecideResult, dict[str, Any]]:
        if self._owner is None:
            raise PermissionDenied("contact current-source owner is unavailable")
        if ctx.capability != "peo01" or ctx.identity.tenant_id != scope.tenant_id:
            raise InvalidValue("contact preparation run scope differs")
        with self._connect() as conn, conn.transaction():
            scope.apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                prepared = self._owner.validate_run_in_transaction(
                    cur, tenant_id=scope.tenant_id, run_id=ctx.identity.run_id
                )
        public = parse_manager_contact_approval_payload(
            prepared["manager_contact_preview"], prepared["manager_contact_semantic_hash"]
        )
        spec = self._registry.resolve(INQUIRY_POLICY_TOOL, ctx.capability)
        if spec is None:
            raise InvalidValue("contact inquiry policy tool is unavailable")
        preparation_id = str(prepared["id"])
        call = ToolCallEnvelope(
            tool_call_id=str(
                uuid5(
                    NAMESPACE_URL,
                    f"store-os:contact-inquiry:{scope.tenant_id}:{ctx.identity.run_id}:{preparation_id}",
                )
            ),
            identity=ctx.identity,
            tool_name=spec.name,
            category=spec.category,
            action_risk_tier=ActionRiskTier.R3,
            args_schema_ref=spec.args_schema_ref,
            arguments={
                "preparation_ref": f"manager-contact:{preparation_id}",
                "aggregate_payload_hash": prepared["aggregate_payload_hash"],
            },
            idempotency_key=f"f03:vacancy-contact:{preparation_id}",
            policy_version=ctx.policy.policy_version,
            input_schema_hash=spec.input_schema_hash,
            evidence_refs=(
                f"manager-case:{prepared['case_id']}",
                f"vacancy:{prepared['vacancy_id']}",
            ),
        )
        admitted = self._policy.prepare(call, ctx.policy)
        blocked = admitted.decision.kind == "DENY"
        decision = DecideResult(
            model_result=None,
            termination_reason=TerminationReason.POLICY_DENIED
            if blocked
            else TerminationReason.COMPLETED,
            blocked=blocked,
            tool_call=admitted.call,
            tool_decision=admitted.decision,
        )
        return decision, {
            "action_preview": public.action_preview,
            "manager_contact_preview": public.to_payload(),
            "manager_contact_semantic_hash": public.semantic_hash,
            "aggregate_steps": prepared["aggregate_steps"],
            "execute_before": public.review_expires_at.isoformat(),
            "job_type": "aggregate_saga",
            "outbox_idempotency_key": f"f03:vacancy-contact-aggregate:{preparation_id}",
            "payload_ref": f"aggregate-saga:sha256:{prepared['aggregate_payload_hash']}",
            "preview_ref": (
                f"manager-contact:v{public.to_payload()['schema_version']}:"
                f"sha256:{public.semantic_hash}"
            ),
        }
