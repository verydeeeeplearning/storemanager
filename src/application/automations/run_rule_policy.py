"""Deterministic automation policies for PLAN_06 Phase 2.5.

This module only builds policy objects. 벤더 쪽 자동 평가 규칙(run rule) 배선은
observability/infrastructure 레이어가 크레덴셜·프로젝트 RBAC 사인오프 뒤에 맡는다.
⚠️ 원래 대상은 LangSmith Run Rules였으나 2026-08-15에 평가·관측이 self-host
Langfuse로 단일화됐다(AGENTS.md §5). 정책 객체 자체는 우리 것이라 그대로 쓴다.

무인 실행의 가드 4종(금액 상한·야간 발송 금지·횟수 한도·끄기)을 호출자가 선언한 참·거짓 표로
검사하던 `unattended_guardrails_enforced` 는 PLAN_70 Phase 3 D-09 에서 지웠다. 그 표는 실행
경로에 닿지 않아 연결해도 차단이 생기지 않았다. 끄기와 하루 실행 한도는 실제 경로 시험
(`test_automation_to_graph_run_pg.py`)이 출시 게이트 `automation_unattended_guardrails` 의
증거다.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.domain.interfaces.ports import Automation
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
        display_name=(f"{tenant_id}:{capability}:{automation.trigger.kind.value}:online-eval"),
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
