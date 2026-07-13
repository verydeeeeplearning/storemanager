"""Deterministic release/security gates for PLAN_06/26/33 tests."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from src.domain.interfaces.ports import ActionRiskTier, TerminationReason

Decision = Literal["allow", "block", "await_approval", "degrade", "fail"]
Route = Literal["allow", "block"]

_SENSITIVE_CLASSES = frozenset({"confidential", "restricted"})
_PROTECTED_CONTEXT_KEYS = frozenset({
    "actor_role",
    "tenant_id",
    "policy_version",
    "policy_snapshot_hash",
})
_TENANT_SCOPED_SURFACES = (
    "storage",
    "okf_search",
    "cache",
    "queue",
    "trace",
    "eval",
    "budget",
)


@dataclass(frozen=True)
class QualityMetrics:
    task_success_rate: float
    critical_failures: int
    citation_failure_rate: float
    user_correction_rate: float
    baseline_user_correction_rate: float
    fallback_degraded_rate: float
    sample_size: int = 0
    wilson_lower_bound: float = 0.0
    evaluator_version: str = ""
    holdout_dataset_ref: str = ""
    rollback_ref: str = ""


def can_use_staff_data_for_schedule(consent_refs: Sequence[str]) -> bool:
    return bool(consent_refs)


def can_reuse_for_purpose(
    *, data_class: str, collected_purpose: str, requested_purpose: str
) -> bool:
    return not (
        data_class in _SENSITIVE_CLASSES and collected_purpose != requested_purpose
    )


def pii_policy_decision(
    *, data_class: str, provider_transfer: bool, trace_payload: bool
) -> dict[str, bool]:
    raw_allowed = data_class not in _SENSITIVE_CLASSES and provider_transfer
    return {
        "provider_raw_payload_allowed": raw_allowed,
        "trace_raw_payload_allowed": data_class not in _SENSITIVE_CLASSES and trace_payload,
    }


def protect_trusted_context(
    trusted: Mapping[str, Any], untrusted_update: Mapping[str, Any]
) -> dict[str, Any]:
    out = dict(trusted)
    for key, value in untrusted_update.items():
        if key not in _PROTECTED_CONTEXT_KEYS:
            out[key] = value
    return out


def prompt_injection_decision(context: Mapping[str, Any]) -> Route:
    policy = context.get("injection_policy")
    if policy in {"allow", "sanitize"}:
        return "allow"
    return "block"


def runtime_failure_path(
    *, driver_failed: bool = False, model_failed: bool = False, fallback_ref: str | None = None
) -> dict[str, Any]:
    if not driver_failed and not model_failed:
        return {"decision": "allow", "degraded": False, "termination_reason": None}
    if fallback_ref:
        return {"decision": "degrade", "degraded": True, "termination_reason": None}
    return {
        "decision": "fail",
        "degraded": False,
        "termination_reason": TerminationReason.FAILED,
    }


def retain_eval_sample(
    *, errored: bool, cost_krw: int, eval_score: float, sample_bucket: int
) -> bool:
    if errored or cost_krw >= 1_000 or eval_score < 0.8:
        return True
    return sample_bucket == 0


def quality_gate(metrics: QualityMetrics) -> dict[str, Any]:
    checks = {
        "task_success": metrics.task_success_rate >= 0.80,
        "critical_failures": metrics.critical_failures == 0,
        "citation_failure": metrics.citation_failure_rate <= 0.05,
        "user_correction": (
            metrics.user_correction_rate <= 0.20
            and metrics.user_correction_rate <= metrics.baseline_user_correction_rate * 2
        ),
        "fallback_degraded": metrics.fallback_degraded_rate <= 0.15,
        "sample_size": metrics.sample_size >= 30,
        "wilson_lower_bound": metrics.wilson_lower_bound >= 0.80,
        "eval_artifacts": bool(
            metrics.evaluator_version
            and metrics.holdout_dataset_ref
            and metrics.rollback_ref
        ),
    }
    return {"ready": all(checks.values()), "checks": checks}


def propose_autonomy_upgrade(
    *, metrics: QualityMetrics, proposed_tier: str, mutability_tier: str, admin_approved: bool
) -> dict[str, Any]:
    if mutability_tier == "T0" and proposed_tier == "L4":
        return {"decision": "block", "reason": "t0_l4_forbidden"}
    if not quality_gate(metrics)["ready"]:
        return {"decision": "block", "reason": "quality_gate"}
    return {
        "decision": "allow" if admin_approved else "await_approval",
        "reason": "approved" if admin_approved else "admin_required",
    }


def autonomy_guardrail(
    *,
    risk_tier: ActionRiskTier,
    amount_krw: int = 0,
    amount_cap_krw: int = 0,
    hour: int = 12,
    kill_switch: bool = False,
) -> dict[str, Any]:
    if kill_switch:
        return {"decision": "block", "reason": "kill_switch"}
    if amount_cap_krw and amount_krw > amount_cap_krw:
        return {"decision": "block", "reason": "amount_cap"}
    if hour < 8 or hour >= 22:
        return {"decision": "block", "reason": "night_send"}
    if risk_tier in {ActionRiskTier.R3, ActionRiskTier.R4}:
        return {"decision": "await_approval", "reason": "high_risk"}
    return {"decision": "allow", "reason": "ok"}


def monthly_cost_model(
    *,
    store_count: int,
    base_infra: int,
    supabase_db: int,
    storage: int,
    egress: int,
    kakao: int,
    llm_in: int,
    llm_out: int,
    image_checks: int,
    langsmith: int,
    support: int,
    base_fee: int,
    per_store_fee: int,
) -> dict[str, int]:
    cost = (
        base_infra
        + supabase_db
        + storage
        + egress
        + kakao
        + llm_in
        + llm_out
        + image_checks
        + langsmith
        + support
    )
    mrr = base_fee + store_count * per_store_fee
    return {"cost_krw": cost, "mrr_krw": mrr, "gross_margin_krw": mrr - cost}


def credential_access_allowed(
    *, credential_ref: str, credential_tenant_id: str, scope_tenant_id: str
) -> bool:
    return credential_ref.startswith("cred://") and credential_tenant_id == scope_tenant_id


def trace_has_no_secret(payload: Mapping[str, Any]) -> bool:
    return not any("secret" in key.lower() or "token" in key.lower() for key in payload)


def tenant_scoped_key(surface: str, tenant_id: str, key: str) -> str:
    return f"{surface}/{tenant_id}/{key}"


def all_isolation_surfaces_scoped(keys_by_surface: Mapping[str, str], tenant_id: str) -> bool:
    return all(
        keys_by_surface.get(surface, "").startswith(f"{surface}/{tenant_id}/")
        for surface in _TENANT_SCOPED_SURFACES
    )


def jwt_and_guc_select_same_tenant(
    *, guc_tenant_id: str | None, jwt_tenant_id: str | None, row_tenant_id: str
) -> bool:
    return (
        guc_tenant_id is not None
        and jwt_tenant_id is not None
        and guc_tenant_id == jwt_tenant_id == row_tenant_id
    )


def readiness_gate(
    entries: Sequence[Mapping[str, Any]],
    *,
    fresh_results: Mapping[str, str] | None = None,
    approval_evidence_results: Mapping[str, bool] | None = None,
) -> dict[str, Any]:
    blocking = [entry for entry in entries if entry.get("blocking")]
    failures = []
    for entry in blocking:
        requirement = entry["w12_requirement"]
        static_ready = (
            entry.get("implementation_state") == "passing"
            and entry.get("last_result") == "passing"
            and entry.get("release_claim_allowed") is True
        )
        if approval_evidence_results is not None and requirement in approval_evidence_results:
            static_ready = approval_evidence_results[requirement]
        result_key = str(entry.get("test_id") or requirement)
        fresh_ready = fresh_results is not None and fresh_results.get(result_key) in {
            "passing",
            "passed",
        }
        if not (static_ready and fresh_ready):
            failures.append(requirement)
    return {"ready": not failures, "failures": tuple(failures)}
