from dataclasses import fields, is_dataclass
from typing import get_args, get_type_hints

from src.domain.interfaces import ports


def _field_names(cls):
    return {f.name for f in fields(cls)}


def _assert_exact_fields(cls, expected: set[str]) -> None:
    assert _field_names(cls) == expected


def test_runtime_contract_names_exist():
    """PLAN_27 runtime contracts are part of the contract-first domain surface."""
    for name in (
        "RuntimeIdentity",
        "RuntimeControlKnobs",
        "ActionRiskTier",
        "TerminationReason",
        "PolicySnapshot",
        "PrivacyDecision",
        "ToolCallEnvelope",
        "ToolDecision",
        "ToolDecisionKind",
        "SideEffectJob",
        "ReviewJob",
        "RunStateStore",
        "Checkpointer",
        "ModelGatewayPort",
        "ToolPolicyGateway",
        "PolicyProviderPort",
    ):
        assert hasattr(ports, name), f"runtime contract missing: {name}"


def test_runtime_value_objects_are_real_types():
    """Runtime/privacy/tool contracts expose typed fields instead of Any aliases."""
    assert is_dataclass(ports.RuntimeIdentity)
    assert is_dataclass(ports.RuntimeControlKnobs)
    assert is_dataclass(ports.PolicySnapshot)
    assert is_dataclass(ports.PrivacyDecision)
    assert is_dataclass(ports.ModelRequest)
    assert is_dataclass(ports.ToolCallEnvelope)
    assert is_dataclass(ports.SideEffectJob)
    assert is_dataclass(ports.ReviewJob)

    assert {tier.value for tier in ports.ActionRiskTier} == {"R0", "R1", "R2", "R3", "R4"}
    _assert_exact_fields(ports.ModelRequest, {
        "request_id",
        "identity",
        "purpose",
        "data_class",
        "pii_categories",
        "consent_refs",
        "legal_basis",
        "redaction_profile",
        "trace_policy",
        "eval_sampling_policy",
        "retention_class",
        "provider_allowlist",
        "model_policy_version",
        "prompt_ref",
        "payload_refs",
        "privacy_decision",
        "raw_payload",
    })
    _assert_exact_fields(ports.ToolCallEnvelope, {
        "tool_call_id",
        "identity",
        "tool_name",
        "category",
        "action_risk_tier",
        "args_schema_ref",
        "arguments",
        "idempotency_key",
        "policy_version",
        "input_schema_hash",
        "input_payload_ref",
        "requested_at",
    })
    _assert_exact_fields(ports.ToolDecision, {
        "kind",
        "reason",
        "approval_request_id",
        "fallback_result",
    })


def test_runtime_identity_matches_spec_and_plan_01_required_fields():
    """RuntimeIdentity must carry actor, trace, and pinned version refs for replay/audit."""
    _assert_exact_fields(ports.RuntimeIdentity, {
        "tenant_id",
        "store_id",
        "actor_id",
        "actor_role",
        "session_id",
        "thread_id",
        "run_id",
        "trace_id",
        "event_id",
        "idempotency_key",
        "graph_version",
        "prompt_version",
        "agent_version",
        "model_name",
        "tool_registry_version",
        "model_policy_version",
        "policy_version",
        "okf_commit_sha",
        "ruleset_version",
    })


def test_runtime_control_knobs_cover_budget_timeout_and_termination_contracts():
    """Budget and timeout guards are active contract fields, not later implementation notes."""
    _assert_exact_fields(ports.RuntimeControlKnobs, {
        "max_turns",
        "step_budget",
        "token_budget",
        "wall_clock_timeout_ms",
        "per_tool_timeout_ms",
        "retry_policy",
        "hitl_checkpoint",
        "max_subagents",
        "max_tool_calls",
        "max_runtime_ms",
        "max_action_risk_tier",
        "termination_reason",
    })
    assert {reason.value for reason in ports.TerminationReason} == {
        "completed",
        "failed",
        "timed_out",
        "budget_exhausted",
        "cancelled",
        "approval_rejected",
        "version_unavailable",
    }


def test_tool_decision_kind_matches_spec_exactly():
    expected = {
        "DENY",
        "EXECUTE_SYNC",
        "STAGE_AND_INTERRUPT",
        "ENQUEUE_OUTBOX_AFTER_APPROVAL",
        "DEGRADE",
    }
    assert {kind.value for kind in ports.ToolDecisionKind} == expected
    assert set(get_args(get_type_hints(ports.ToolDecision)["kind"])) == expected


def test_policy_snapshot_matches_phase_1_static_registry_contract():
    _assert_exact_fields(ports.PolicySnapshot, {
        "tenant_id",
        "policy_version",
        "tool_registry_version",
        "model_policy_version",
        "tool_policy_version",
        "budget_policy_version",
        "approval_policy_version",
        "allowed_tools",
        "allowed_models",
        "approval_thresholds",
        "autonomy_limits",
        "budget_caps",
        "trace_retention_policy",
        "data_classification_policy_ref",
        "redaction_policy_ref",
        "trace_policy_ref",
        "provider_allowlist",
    })


def test_async_jobs_and_privacy_decision_are_typed_contracts():
    _assert_exact_fields(ports.SideEffectJob, {
        "job_id",
        "identity",
        "proposer_actor_id",
        "approver_actor_id",
        "tool_call_id",
        "approval_request_id",
        "action_risk_tier",
        "policy_version",
        "idempotency_key",
        "payload_ref",
        "target",
    })
    _assert_exact_fields(ports.ReviewJob, {
        "review_run_id",
        "parent_run_id",
        "identity",
        "eval_dataset_ref",
        "trace_refs",
        "policy_version",
        "status",
    })
    _assert_exact_fields(ports.PrivacyDecision, {
        "decision_id",
        "request_id",
        "purpose",
        "data_class",
        "allowed_provider_transfer",
        "redaction_profile",
        "trace_policy",
        "legal_basis",
        "consent_refs",
        "policy_version",
        "reason",
    })
