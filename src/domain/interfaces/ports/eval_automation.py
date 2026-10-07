"""Eval·promotion·automation 계약.

eval/promotion 계약(PLAN_11 §8)·EDD×Loop 판정과 환류(PLAN_33)·trigger/automation.

게이트 분류, 평가 계약, 평가자 버전, 루브릭 레지스트리, 캘리브레이션 보고서, 트리아지 인박스 포트는
소비자가 없어 PLAN_70 Phase 2 에서 지웠다. 필요하면 git 이력에서 복원한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from src.domain.interfaces.ports.policy import PolicySnapshotRef
from src.domain.interfaces.ports.runtime_control import ActionRiskTier, RuntimeIdentity


@dataclass(frozen=True)
class ReviewJob:
    review_run_id: str
    parent_run_id: str
    identity: RuntimeIdentity
    eval_dataset_ref: str
    trace_refs: tuple[str, ...]
    policy_version: str  # denormalized index; canonical freeze는 policy_snapshot_ref (PLAN_27 §4.5)
    policy_snapshot_ref: PolicySnapshotRef
    status: Literal["pending", "running", "completed", "failed"]


# ── Eval/Promotion 계약 (PLAN_31 §8.1 + PLAN_11 §8 [T8-F8]) ──
# 필드 SSOT: PLAN_11 §132-136 (PLAN_28 §2·§6 참조). 동작(threshold·승급)은 PLAN_11 소유.
# RollbackTarget은 이 묶음 제외 — runtime replay 계약이라 PLAN_27 Task 6~7과 관리(PLAN_28 §6).
# EvaluatorVersion, JudgeCalibrationReport, EvalRubricRegistry 는 소비자가 없어
# PLAN_70 Phase 2 에서 지웠다.
@dataclass(frozen=True)
class HoldoutDatasetRef:
    """홀드아웃 데이터셋 버전 참조 (PLAN_11 §134·§67, 의미 정정 PLAN_33).

    sha_ref는 **평가 벤더의 데이터셋 버전 핀**이다 — content-SHA가 아니라 벤더가 주는
    tag 또는 as_of timestamp를 담는다. ⚠️ 원래 이 의미는 LangSmith 기준으로 적혔으나
    평가·관측이 self-host Langfuse로 단일화되면서(2026-08-15) 벤더가 바뀌었다.
    Langfuse 쪽 정본 배선은 `src/infrastructure/evaluation/`이고, repo 골든이 단방향
    정본이다(`langfuse_dataset.require_ref_only` — 데이터셋에 원문이 실릴 자리가 없다).
    필드명 sha_ref는 계약 호환성 위해 유지(rename은 별도 동기화 PR).
    """

    sha_ref: str  # 평가 벤더 dataset tag 또는 as_of timestamp (content-SHA 아님)
    capability: str
    tenant_scope: str


@dataclass(frozen=True)
class EvalBacktestRun:
    """배포 전 백테스트 실행 (PLAN_11 §132). evaluator_version은 평가자 버전 id 문자열."""

    run_id: str
    baseline_window: str
    evaluator_version: str


@dataclass(frozen=True)
class PromotionProposal:
    """자율성 승급 제안 (PLAN_11 §136). 원 run의 identity/policy를 freeze로 carry(replay)."""

    identity: RuntimeIdentity
    policy_snapshot_ref: PolicySnapshotRef
    proposed_tier: str


# ── PLAN_33 EDD×Loop 합성 계약 ──
# 임계값·calibration·promotion 동작은 PLAN_11, 정지 강제 배선은 PLAN_27,
# sink 운영은 PLAN_29가 소유한다.
# 게이트 분류(GateType, EnforcementMode), 평가 계약(EvaluationContract, EvalLayerSpec,
# EvalLoopLevel), 트리아지 인박스 포트(AutomationInbox)는 소비자가 없어
# PLAN_70 Phase 2 에서 지웠다.
@dataclass(frozen=True)
class JudgeVerdict:
    """LLM-as-Judge 단일 카테고리 판정 (PLAN_33 L1/L2/L3).

    rubric 점수+threshold가 아니라 카테고리별 go/no_go(bool) + 사유 누적. choices=list[float]
    제약상 카테고리당 별도 judge이므로 verdict는 단일 카테고리에 대한 bool이다.
    벤더 매핑(예): score(run_id, name=category, value=1|0, comment=reason),
    feedback_source=typed AutoEval 객체(scalar 아님). 운영 배선은 PLAN_29.
    disagreement_threshold/calibration은 PLAN_11 소유.
    """

    verdict: Literal["go", "no_go"]
    category: str  # feedback_key (카테고리당 1 judge)
    reason: str  # judge 분석 사유 → 벤더 score comment 누적
    evaluator_version: str  # 평가자 버전 id(재현성)
    run_id: str  # ObservabilityEnvelope 결박(sink join, NOT NULL)
    trace_id: str


@dataclass(frozen=True)
class FeedbackFlywheelEntry:
    """실패/교정 trace → holdout 데이터셋 환류 1건 (PLAN_33 L3→L2 inward-promotion).

    'traces are not automatically datasets' — sme_approved·redaction_applied·
    assertion_eval_passed 3단계 모두 통과한 entry만 golden dataset으로 승격된다(코드 강제).
    벤더 매핑(예): 성공 run 조회 → dataset 생성 → item 추가(input/expected_output).
    correction_ref != None이면 golden seed(create_feedback(correction=)·
    Run Rule add_to_dataset_prefer_correction). 승급 임계·동작은 PLAN_11(golden flywheel).
    """

    source_run_id: str
    target_dataset_ref: str  # HoldoutDatasetRef.sha_ref(=as_of/tag) 대상
    inputs_ref: str
    outputs_ref: str
    correction_ref: str | None  # 사람 교정값(golden seed). None이면 라벨 후보만
    sme_approved: bool  # 3단계 게이트 ① SME 승인
    redaction_applied: bool  # 3단계 게이트 ② redaction/anonymization 완료
    assertion_eval_passed: bool  # 3단계 게이트 ③ assertion-based 사전 검증
    promotion_status: Literal["candidate", "promoted", "rejected"]


class TriggerKind(StrEnum):
    """Automation 트리거 종류 (PLAN_33 갭 ④). MVP=schedule/event, goal=Phase 2 fail-closed."""

    SCHEDULE = "schedule"  # cron/interval
    EVENT = "event"  # 도메인 이벤트(예: 마감 임박·신규 지원금)
    GOAL = "goal"  # 사장 선언 목표 기반 재평가


@dataclass(frozen=True)
class TriggerSpec:
    """Automation 발동 조건 (PLAN_33). policy_snapshot_ref로 frozen replay 일관."""

    trigger_id: str
    kind: TriggerKind
    capability: str
    cron_expr: str | None  # SCHEDULE 전용
    event_name: str | None  # EVENT 전용(ObservabilityEnvelope.event_name vocabulary)
    goal_ref: str | None  # GOAL 전용
    policy_snapshot_ref: PolicySnapshotRef  # 발동 시 frozen policy로 run 시작(replay 일관)


@dataclass(frozen=True)
class Automation:
    """트리거→capability run 바인딩 + 자율도 (PLAN_33 갭 ④)."""

    automation_id: str
    identity: RuntimeIdentity
    trigger: TriggerSpec
    max_action_risk_tier: ActionRiskTier  # 자동 발동 run의 위험 상한(R3+는 HITL 의무)
    enabled: bool = True
