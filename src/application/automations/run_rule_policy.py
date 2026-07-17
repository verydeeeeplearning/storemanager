"""Deterministic automation policies for PLAN_06 Phase 2.5.

This module only builds policy objects. LangSmith Run Rule REST/Terraform
wiring belongs to the observability/infrastructure layer after credentials and
project RBAC are signed off.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from src.domain.interfaces.ports import Automation, TriggerKind
from src.domain.services.business_sli import EVALUATOR_VERSION as BUSINESS_SLI_EVALUATOR


@dataclass(frozen=True)
class RunRulePolicy:
    display_name: str
    sampling_rate: float
    filter: tuple[str, ...]
    evaluators: tuple[str, ...]
    code_evaluators: tuple[str, ...]
    add_to_annotation_queue_id: str
    group_by: str
    alerts: tuple[str, ...]
    retention_class: str


@dataclass(frozen=True)
class TriageInboxRoute:
    tenant_id: str
    run_id: str
    annotation_queue_id: str
    reason: str
    tenant_scope_key: str


_UNATTENDED_TRIGGERS = frozenset({TriggerKind.SCHEDULE, TriggerKind.EVENT})
_REQUIRED_UNATTENDED_GUARDRAILS = (
    "amount_cap",
    "night_send_block",
    "rate_limit",
    "kill_switch",
)


def build_online_eval_run_rule(
    automation: Automation,
    *,
    annotation_queue_id: str,
    sampling_rate: float,
    evaluators: tuple[str, ...] = ("quality_judge",),
    code_evaluators: tuple[str, ...] = (
        "total_cost",
        "error_count",
        BUSINESS_SLI_EVALUATOR,
    ),
) -> RunRulePolicy:
    if not 0 < sampling_rate <= 1:
        raise ValueError("sampling_rate must be in (0, 1]")
    if not code_evaluators:
        raise ValueError("online evaluation requires a deterministic code evaluator")

    tenant_id = automation.identity.tenant_id
    capability = automation.trigger.capability
    return RunRulePolicy(
        display_name=(
            f"{tenant_id}:{capability}:{automation.trigger.kind.value}:online-eval"
        ),
        sampling_rate=sampling_rate,
        filter=(
            f"eq(metadata.tenant_id,{tenant_id})",
            f"eq(metadata.capability,{capability})",
        ),
        evaluators=evaluators,
        code_evaluators=code_evaluators,
        add_to_annotation_queue_id=annotation_queue_id,
        group_by="thread_id",
        alerts=("total_cost", "error_count"),
        retention_class="extended",
    )


def route_eval_to_triage_inbox(
    *,
    tenant_id: str,
    run_id: str,
    eval_passed: bool,
    user_correction: bool,
    annotation_queue_id: str,
) -> TriageInboxRoute | None:
    if eval_passed and not user_correction:
        return None
    reason = "user_correction" if user_correction else "eval_failed"
    return TriageInboxRoute(
        tenant_id=tenant_id,
        run_id=run_id,
        annotation_queue_id=annotation_queue_id,
        reason=reason,
        tenant_scope_key=f"{tenant_id}:{run_id}",
    )


def unattended_guardrails_enforced(
    *,
    trigger_kind: TriggerKind,
    guardrails: Mapping[str, bool],
) -> bool:
    if trigger_kind not in _UNATTENDED_TRIGGERS:
        return True
    return all(guardrails.get(name) is True for name in _REQUIRED_UNATTENDED_GUARDRAILS)
