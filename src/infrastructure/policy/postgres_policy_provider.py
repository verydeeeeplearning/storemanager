"""Tenant-scoped production policy snapshots for newly-created agent runs.

The control-plane row is read exactly once at run creation.  The returned full
``PolicySnapshot`` is subsequently frozen with the run; resume/retry paths never
consult this adapter again.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

from src.domain.errors import InvalidValue
from src.domain.interfaces.ports import (
    HITL_APPROVAL_TIMEOUT_KEY,
    MAX_HITL_APPROVAL_TIMEOUT_MS,
    MIN_HITL_APPROVAL_TIMEOUT_MS,
    PolicySnapshot,
    RuntimeIdentity,
    ToolRegistryPort,
)
from src.domain.services.capability_catalog import require_capability
from src.domain.services.observability import TRACE_RETENTION_CLASS_KEY
from src.infrastructure.kernel.policy_hook import StaticToolRegistry
from src.infrastructure.persistence.delegation_policy_repository import (
    PostgresDelegationPolicyRepository,
)
from src.infrastructure.persistence.tenant_scope import GucTenantScope

ConnFactory = Callable[[], Connection]

_DEFAULT_BUDGET_CAPS: Mapping[str, int] = {
    "max_turns": 8,
    "step_budget": 40,
    "max_input_tokens": 200_000,
    "max_output_tokens": 40_000,
    "max_cost_krw": 5_000,
    "max_no_progress_turns": 3,
    "max_repeated_tool_calls": 4,
}


def _string_list(value: Any, field: str) -> tuple[str, ...]:
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise InvalidValue(f"tenant policy {field} must be a list of non-empty strings")
    if len(value) != len(set(value)):
        raise InvalidValue(f"tenant policy {field} contains duplicates")
    return tuple(value)


class PostgresPolicyProvider:
    """Build a full fail-closed snapshot from one RLS-scoped policy row."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        registry: ToolRegistryPort | None = None,
        provider_allowlist: tuple[str, ...] = ("deepseek",),
        budget_caps: Mapping[str, int] | None = None,
        embedding_provider: str | None = None,
        embedding_model: str | None = None,
        review_model: str | None = None,
    ) -> None:
        if (embedding_provider is None) != (embedding_model is None):
            raise ValueError("embedding provider and model must be configured together")
        if embedding_provider is not None and embedding_provider not in provider_allowlist:
            raise ValueError("embedding provider must be in provider_allowlist")
        self._connect = conn_factory
        self._registry = registry or StaticToolRegistry()
        self._providers = tuple(provider_allowlist)
        self._budget_caps = dict(budget_caps or _DEFAULT_BUDGET_CAPS)
        self._embedding_provider = embedding_provider
        self._embedding_model = embedding_model
        self._review_model = review_model

    def snapshot_for(self, identity: RuntimeIdentity, *, capability: str) -> PolicySnapshot:
        if not identity.model_name:
            raise InvalidValue("a frozen model is required before policy snapshot creation")
        if not capability.strip():
            raise InvalidValue("capability is required for tool-policy projection")
        with self._connect() as conn, conn.transaction():
            GucTenantScope(identity.tenant_id).apply(conn)
            with conn.cursor(row_factory=dict_row) as cur:
                return self.snapshot_from_cursor(cur, identity, capability=capability)

    def snapshot_from_cursor(
        self, cur: Any, identity: RuntimeIdentity, *, capability: str
    ) -> PolicySnapshot:
        """Read and freeze policy inside the caller's atomic run-create transaction."""
        if not identity.model_name:
            raise InvalidValue("a frozen model is required before policy snapshot creation")
        if not capability.strip():
            raise InvalidValue("capability is required for tool-policy projection")
        cur.execute(
            "SELECT monthly_model_budget_krw,max_runs_per_day,allowed_models,"
            "allowed_tools,hitl_approval_timeout_ms,updated_at FROM tenant_policies "
            "WHERE tenant_id=%s FOR SHARE",
            (identity.tenant_id,),
        )
        row = cur.fetchone()
        if row is None:
            raise InvalidValue("tenant policy is not configured")

        allowed_models = _string_list(row["allowed_models"], "allowed_models")
        configured_tools = _string_list(row["allowed_tools"], "allowed_tools")
        if identity.model_name not in allowed_models:
            raise InvalidValue("the selected runtime model is not allowed by tenant policy")
        if not self._providers:
            raise InvalidValue("provider allowlist is empty")
        hitl_timeout_ms = row["hitl_approval_timeout_ms"]
        if (
            type(hitl_timeout_ms) is not int
            or not MIN_HITL_APPROVAL_TIMEOUT_MS <= hitl_timeout_ms <= MAX_HITL_APPROVAL_TIMEOUT_MS
        ):
            raise InvalidValue("tenant HITL approval timeout is invalid")

        tools: dict[str, str] = {}
        for name in configured_tools:
            canonical = self._registry.resolve(name, "")
            if canonical is None:
                raise InvalidValue(f"tenant policy tool {name!r} is unknown")
            spec = self._registry.resolve(name, capability)
            if spec is None:
                # Tenant policy is global, while each registry entry can be scoped to a
                # capability.  Freeze the per-run intersection; a known tool intended for
                # another capability must not make this run impossible to create.
                continue
            tools[name] = spec.action_risk_tier.value

        monthly_cap = int(row["monthly_model_budget_krw"])
        if monthly_cap <= 0:
            raise InvalidValue("tenant model budget is disabled")
        budget_caps = dict(self._budget_caps)
        budget_caps["max_cost_krw"] = min(budget_caps["max_cost_krw"], monthly_cap)
        if any(type(value) is not int or value <= 0 for value in budget_caps.values()):
            raise InvalidValue("tenant runtime budget caps must be positive integers")

        # 근거 대조 슬롯 (PLAN_46 Phase 3). 테넌트 정책이 허용하지 않거나 판정 모델과
        # 같으면 **비운다** — 그러면 게이트웨이가 review 호출을 차단하고, 근거를 대조하지
        # 못한 판정은 알림이 되지 않는다. 조용히 identity로 되돌아가지 않는 것이 요점이다.
        review_model = self._review_model
        if review_model is not None and (
            review_model not in allowed_models or review_model == identity.model_name
        ):
            review_model = None
        review_provider = self._providers[0] if review_model else None

        definition = require_capability(capability)
        delegation = PostgresDelegationPolicyRepository.compile_from_cursor(
            cur,
            tenant_id=identity.tenant_id,
            store_id=identity.store_id,
            feature_id=definition.feature_ids[0],
            now=datetime.now(UTC),
        )

        frozen_source = {
            "tenant_id": identity.tenant_id,
            "updated_at": row["updated_at"].isoformat(),
            "model": identity.model_name,
            "allowed_models": allowed_models,
            "allowed_tools": tools,
            "providers": self._providers,
            "embedding_provider": self._embedding_provider,
            "embedding_model": self._embedding_model,
            "review_provider": review_provider,
            "review_model": review_model,
            "versions": {
                "policy": identity.policy_version,
                "model_policy": identity.model_policy_version,
                "tool_registry": identity.tool_registry_version,
            },
            "budget_caps": budget_caps,
            "max_runs_per_day": int(row["max_runs_per_day"]),
            HITL_APPROVAL_TIMEOUT_KEY: hitl_timeout_ms,
            "delegation_policy_ref": delegation.delegation_policy_ref,
            "delegation_policy_version": delegation.delegation_policy_version,
            "delegation_policy_hash": delegation.delegation_policy_hash,
            "compiled_authorization_digest": delegation.compiled_authorization_digest,
            "revocation_epoch": delegation.revocation_epoch,
        }
        digest = hashlib.sha256(
            json.dumps(
                frozen_source,
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
        return PolicySnapshot(
            tenant_id=identity.tenant_id,
            snapshot_hash=f"sha256:{digest}",
            policy_version=identity.policy_version,
            tool_registry_version=identity.tool_registry_version,
            model_policy_version=identity.model_policy_version,
            tool_policy_version=f"tool-policy:{identity.policy_version}",
            budget_policy_version=f"budget-policy:{identity.policy_version}",
            approval_policy_version=f"approval-policy:{identity.policy_version}",
            data_classification_policy_ref="dc1",
            redaction_policy_ref="redact-contact-v1",
            trace_policy_ref="trace-redacted-v1",
            delegation_policy_ref=delegation.delegation_policy_ref,
            delegation_policy_version=delegation.delegation_policy_version,
            delegation_policy_hash=delegation.delegation_policy_hash,
            compiled_authorization_digest=delegation.compiled_authorization_digest,
            revocation_epoch=delegation.revocation_epoch,
            allowed_tools=tools,
            allowed_models=allowed_models,
            approval_thresholds={
                "R3": "store_mgr",
                "R4": "tenant",
                HITL_APPROVAL_TIMEOUT_KEY: str(hitl_timeout_ms),
            },
            autonomy_limits={
                "max_tool_calls": 8,
                "max_tool_calls_per_day": 1_000,
                "max_subagents": 3,
            },
            budget_caps=budget_caps,
            # 🔴 키를 상수로 맞춘다(M-1b). 여기는 `"retention_class"` 를 넣고 소비자
            #    (`runtime_trace._record_snapshot`)는 `"runtime"` 을 읽어서, 모든 span 의
            #    `retention_class` 가 정책이 아니라 **기본 상수**였다. 이름이 비슷해서
            #    양쪽 코드를 읽어도 어긋난 것이 보이지 않는다 — 그래서 상수를 공유한다.
            trace_retention_policy={TRACE_RETENTION_CLASS_KEY: "trace_standard"},
            provider_allowlist=self._providers,
            embedding_provider=self._embedding_provider,
            embedding_model=self._embedding_model,
            review_provider=review_provider,
            review_model=review_model,
        )
