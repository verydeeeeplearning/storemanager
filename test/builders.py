"""런타임 계약 인스턴스 빌더 — 테스트용 최소 생성기 (US-04/05/06 공용)."""

from __future__ import annotations

from typing import Any, Literal

from src.domain.interfaces.ports import (
    ActionRiskTier,
    Automation,
    ModelRequest,
    ModelUsage,
    PolicySnapshot,
    PolicySnapshotRef,
    RunContext,
    RuntimeControlKnobs,
    RuntimeIdentity,
    TokenBudget,
    ToolCallEnvelope,
    ToolDecision,
    TriggerKind,
    TriggerSpec,
)
from src.domain.services.model_pricing import estimate_cost_krw

_TENANT = "11111111-1111-1111-1111-111111111111"


def make_model_usage(
    *,
    model_name: str = "claude",
    input_tokens: int = 1,
    output_tokens: int = 1,
    estimated_cost_krw: int | None = None,
    latency_ms: int = 1,
    usage_provenance: Literal["measured", "estimated"] = "measured",
    usage_estimator_version: str = "provider-reported",
) -> ModelUsage:
    return ModelUsage(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        model_name=model_name,
        latency_ms=latency_ms,
        estimated_cost_krw=(
            estimate_cost_krw(model_name, input_tokens, output_tokens)
            if estimated_cost_krw is None
            else estimated_cost_krw
        ),
        usage_provenance=usage_provenance,
        usage_estimator_version=usage_estimator_version,
    )


def make_identity(
    *, tenant_id: str = _TENANT, actor_role: str = "tenant", **kw: Any
) -> RuntimeIdentity:
    base = dict(
        tenant_id=tenant_id,
        store_id=None,
        actor_id="actor-1",
        actor_role=actor_role,
        session_id="s1",
        thread_id="t1",
        run_id="r1",
        trace_id="tr1",
        event_id="e1",
        idempotency_key="idem-1",
        graph_version="g1",
        executable_digest="sha256:" + ("1" * 64),
        prompt_version="p1",
        agent_version="a1",
        model_name="claude",
        tool_registry_version="tr1",
        model_policy_version="mp1",
        policy_version="pv1",
        okf_commit_sha="sha1",
        ruleset_version="rs1",
    )
    base.update(kw)
    return RuntimeIdentity(**base)  # type: ignore[arg-type]


def make_policy(
    *,
    allowed_tools: dict[str, str] | None = None,
    provider_allowlist: tuple[str, ...] = ("anthropic",),
    **kw: Any,
) -> PolicySnapshot:
    base = dict(
        tenant_id=_TENANT,
        snapshot_hash="h1",
        policy_version="pv1",
        tool_registry_version="tr1",
        model_policy_version="mp1",
        tool_policy_version="tp1",
        budget_policy_version="bp1",
        approval_policy_version="ap1",
        data_classification_policy_ref="dc1",
        redaction_policy_ref="rd1",
        trace_policy_ref="tp1",
        delegation_policy_ref="delegation-policy:test-default",
        delegation_policy_version=1,
        delegation_policy_hash="d" * 64,
        compiled_authorization_digest="sha256:" + ("e" * 64),
        revocation_epoch=0,
        allowed_tools=allowed_tools or {},
        allowed_models=("claude",),
        approval_thresholds={"hitl_approval_timeout_ms": "259200000"},
        provider_allowlist=provider_allowlist,
    )
    base.update(kw)
    return PolicySnapshot(**base)  # type: ignore[arg-type]


def make_tool_call(
    tool_name: str,
    *,
    category: str,
    tier: ActionRiskTier,
    identity: RuntimeIdentity | None = None,
    **kw: Any,
) -> ToolCallEnvelope:
    # Test calls use the same server-owned schema binding as production.
    from src.infrastructure.kernel.policy_hook import TOOL_SPECS

    spec = TOOL_SPECS.get(tool_name)
    base = dict(
        tool_call_id=f"tc-{tool_name}",
        identity=identity or make_identity(),
        tool_name=tool_name,
        category=category,
        action_risk_tier=tier,
        args_schema_ref=spec.args_schema_ref if spec is not None else f"schema:{tool_name}",
        arguments={},
        idempotency_key=f"idem-{tool_name}",
        policy_version="pv1",
        input_schema_hash=spec.input_schema_hash if spec is not None else "unknown-tool",
    )
    base.update(kw)
    return ToolCallEnvelope(**base)  # type: ignore[arg-type]


def make_sync_decision(**kw: Any) -> ToolDecision:
    """게이트웨이가 in-process 실행을 인가한 결정.

    PLAN_44 Phase 3.2a: `ToolExecutionRegistry.execute`는 `EXECUTE_SYNC` 인가 없이는
    실행하지 않는다. 테스트가 실행 경로를 태우려면 이 인가를 명시해야 한다.
    """
    base = dict(kind="EXECUTE_SYNC", reason="test/read authorized")
    base.update(kw)
    return ToolDecision(**base)  # type: ignore[arg-type]


def make_policy_snapshot_ref(*, tenant_id: str = _TENANT, **kw: Any) -> PolicySnapshotRef:
    base = dict(
        tenant_id=tenant_id,
        snapshot_hash="h1",
        policy_version="pv1",
        tool_registry_version="tr1",
        model_policy_version="mp1",
        tool_policy_version="tp1",
        budget_policy_version="bp1",
        approval_policy_version="ap1",
        data_classification_policy_ref="dc1",
        redaction_policy_ref="rd1",
        trace_policy_ref="trp1",
        delegation_policy_ref="delegation-policy:test-default",
        delegation_policy_version=1,
        delegation_policy_hash="d" * 64,
        compiled_authorization_digest="sha256:" + ("e" * 64),
        revocation_epoch=0,
    )
    base.update(kw)
    return PolicySnapshotRef(**base)  # type: ignore[arg-type]


def make_trigger_spec(
    *, kind: TriggerKind = TriggerKind.SCHEDULE, capability: str = "mon03", **kw: Any
) -> TriggerSpec:
    base: dict[str, Any] = dict(
        trigger_id="trg-1",
        kind=kind,
        capability=capability,
        cron_expr="0 9 * * *" if kind is TriggerKind.SCHEDULE else None,
        event_name="grant.deadline_near" if kind is TriggerKind.EVENT else None,
        goal_ref="goal:1" if kind is TriggerKind.GOAL else None,
        policy_snapshot_ref=make_policy_snapshot_ref(),
    )
    base.update(kw)
    return TriggerSpec(**base)  # type: ignore[arg-type]


def make_automation(
    *,
    trigger: TriggerSpec | None = None,
    max_action_risk_tier: ActionRiskTier = ActionRiskTier.R1,
    enabled: bool = True,
    **kw: Any,
) -> Automation:
    base: dict[str, Any] = dict(
        automation_id="auto-1",
        identity=make_identity(),
        trigger=trigger or make_trigger_spec(),
        max_action_risk_tier=max_action_risk_tier,
        enabled=enabled,
    )
    base.update(kw)
    return Automation(**base)  # type: ignore[arg-type]


def make_run_context(
    *,
    capability: str = "mon03",
    allowed_tools: dict[str, str] | None = None,
    max_turns: int = 8,
    provider_allowlist: tuple[str, ...] = ("openai",),
    lease_owner: str | None = None,
    run_version: int | None = None,
    model_call_id: str | None = "test:node:1",
    **kw: Any,
) -> RunContext:
    """CapabilityTickService 단위 테스트용 RunContext(F-D-1). 실 budget knobs 포함."""
    control = RuntimeControlKnobs(
        max_turns=max_turns,
        step_budget=40,
        # 폭주 제동 값(PLAN_70 Phase 4 · 4.15). 정책 공급자의 기본값과 같다. 운영 driver 는 이
        # 값으로 제동을 만들고, 0 이면 제동 없이 구동하지 않으므로 조립이 실패한다.
        max_no_progress_turns=20,
        max_repeated_tool_calls=30,
        token_budget=TokenBudget(
            max_input_tokens=200_000, max_output_tokens=40_000, max_cost_krw=5_000
        ),
    )
    return RunContext(
        identity=make_identity(**kw),
        policy=make_policy(
            allowed_tools=allowed_tools or {}, provider_allowlist=provider_allowlist
        ),
        control=control,
        capability=capability,
        lease_owner=lease_owner,
        run_version=run_version,
        model_call_id=model_call_id,
    )


def make_model_request(
    *,
    purpose: str = "manual_check",
    data_class: str = "internal",
    identity: RuntimeIdentity | None = None,
    **kw: Any,
) -> ModelRequest:
    base = dict(
        request_id="mr-1",
        identity=identity or make_identity(),
        purpose=purpose,
        data_class=data_class,
        pii_categories=(),
        consent_refs=(),
        legal_basis="contract",
        redaction_profile="default",
        trace_policy="metrics_only",
        eval_sampling_policy="none",
        retention_class="short",
        provider_allowlist=("anthropic",),
        model_policy_version="mp1",
        prompt_ref="prompt:1",
    )
    base.update(kw)
    return ModelRequest(**base)  # type: ignore[arg-type]
