"""Eval·promotion·automation 계약.

eval 6종(PLAN_11 §8)·EDD×Loop 게이트(PLAN_33)·trigger/automation.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal, Protocol, runtime_checkable

from src.domain.interfaces.ports.common import Row
from src.domain.interfaces.ports.policy import PolicySnapshotRef
from src.domain.interfaces.ports.runtime_control import ActionRiskTier, RuntimeIdentity
from src.domain.interfaces.ports.state_runtime import TenantScope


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


# ── Eval/Promotion 계약 6종 (PLAN_31 §8.1 + PLAN_11 §8 [T8-F8]) ──
# 필드 SSOT: PLAN_11 §132-136 (PLAN_28 §2·§6 참조). 동작(threshold·승급)은 PLAN_11 소유.
# RollbackTarget은 이 묶음 제외 — runtime replay 계약이라 PLAN_27 Task 6~7과 관리(PLAN_28 §6).
@dataclass(frozen=True)
class EvaluatorVersion:
    """평가자 버전 (PLAN_11 §133)."""

    version_id: str
    rubric_ref: str
    judge_type: str


@dataclass(frozen=True)
class HoldoutDatasetRef:
    """홀드아웃 데이터셋 버전 참조 (PLAN_11 §134·§67, 의미 정정 PLAN_33).

    sha_ref는 LangSmith 데이터셋 버전 핀이다 — content-SHA가 아니라 update_dataset_tag(as_of=,
    tag=)로 만든 tag 또는 as_of timestamp를 담는다(LangSmith는 content-SHA를 노출하지 않음).
    재현 eval: list_examples(dataset_id, as_of=sha_ref) / splits=list_examples(splits=[...]).
    tenant 필터: filter='exists(metadata,"tenant_id")' (v0.1.83+). 호출 배선은 PLAN_29/PLAN_11.
    필드명 sha_ref는 계약 호환성 위해 유지(rename은 별도 동기화 PR).
    """

    sha_ref: str  # LangSmith dataset tag 또는 as_of timestamp (content-SHA 아님)
    capability: str
    tenant_scope: str


@dataclass(frozen=True)
class JudgeCalibrationReport:
    """LLM-judge 캘리브레이션 (PLAN_11 §135·§127). threshold 초과 → annotation queue."""

    calibration_set_ref: str
    judge_disagreement_threshold: float
    annotation_queue_routing: str


@dataclass(frozen=True)
class EvalBacktestRun:
    """배포 전 백테스트 실행 (PLAN_11 §132). evaluator_version은 EvaluatorVersion 참조."""

    run_id: str
    baseline_window: str
    evaluator_version: str


@dataclass(frozen=True)
class PromotionProposal:
    """자율성 승급 제안 (PLAN_11 §136). 원 run의 identity/policy를 freeze로 carry(replay)."""

    identity: RuntimeIdentity
    policy_snapshot_ref: PolicySnapshotRef
    proposed_tier: str


@dataclass(frozen=True)
class EvalRubricRegistry:
    """eval 계약 묶음 레지스트리 (PLAN_28 §2). capability별 4종 참조 바인딩."""

    capability: str
    evaluator_version_ref: str
    holdout_dataset_ref: str
    judge_calibration_ref: str
    promotion_proposal_schema_ref: str


# ── PLAN_33 EDD×Loop 합성 계약 ──
# 평가를 4중 중첩 루프(L0~L3)의 다층 불변식으로 배치한다. 게이트 3종(Code/LLM-Judge/HITL)의
# *형상·배치*만 여기 소유 — 임계값·calibration·promotion 동작은 PLAN_11, 정지 강제 배선은
# PLAN_27, sink 운영(create_feedback/Run Rule)은 PLAN_29가 소유. 상세: PLAN_33 §4 / 반영맵 §4.1.
class GateType(StrEnum):
    """평가 게이트 분류 (PLAN_33). 모든 EDD 게이트가 결정론적이지 않다."""

    CODE = "code"  # 결정론. 스키마/타입/단위테스트. L0/L1 필수.
    LLM_JUDGE = "llm_judge"  # 확률론. 카테고리별 go/no_go + reason. 단독 사용 가능. L1품질/L2/L3.
    HITL = "hitl"  # 인간. 최소화 대상 — 비가역·고위험 side-effect에만.


class EnforcementMode(StrEnum):
    """게이트 강제 모드 (PLAN_33). 자율도∝결정론 — 안쪽일수록 DETERMINISTIC_BLOCK 의무."""

    DETERMINISTIC_BLOCK = "deterministic_block"  # 위반 시 코드가 차단(side-effect 0). L0/L1 필수.
    ADVISORY_ALERT = "advisory_alert"  # judge no_go 누적/online eval alert. L2/L3.
    HITL_APPROVAL = "hitl_approval"  # 사람 승인 게이트. 비가역·고위험만.


@dataclass(frozen=True)
class JudgeVerdict:
    """LLM-as-Judge 단일 카테고리 판정 (PLAN_33 L1/L2/L3).

    rubric 점수+threshold가 아니라 카테고리별 go/no_go(bool) + 사유 누적. choices=list[float]
    제약상 카테고리당 별도 judge이므로 verdict는 단일 카테고리에 대한 bool이다.
    LangSmith 매핑: create_feedback(run_id, key=category, score=1|0, comment=reason),
    feedback_source=typed AutoEval 객체(scalar 아님). 운영 배선은 PLAN_29.
    disagreement_threshold/calibration은 JudgeCalibrationReport+PLAN_11 소유.
    """

    verdict: Literal["go", "no_go"]
    category: str  # feedback_key (카테고리당 1 judge)
    reason: str  # judge 분석 사유 → LangSmith comment 누적
    evaluator_version: str  # EvaluatorVersion.version_id 참조(재현성)
    run_id: str  # ObservabilityEnvelope 결박(sink join, NOT NULL)
    trace_id: str


@dataclass(frozen=True)
class FeedbackFlywheelEntry:
    """실패/교정 trace → holdout 데이터셋 환류 1건 (PLAN_33 L3→L2 inward-promotion).

    'traces are not automatically datasets' — sme_approved·redaction_applied·
    assertion_eval_passed 3단계 모두 통과한 entry만 golden dataset으로 승격된다(코드 강제).
    LangSmith 매핑: 명시적 list_runs(error=False)→create_dataset→create_example(inputs,outputs).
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


EvalLoopLevel = Literal["L0_step", "L1_run", "L2_release", "L3_production"]


@dataclass(frozen=True)
class EvalLayerSpec:
    """한 평가 층(L0~L3)의 게이트 배치 (PLAN_33)."""

    level: EvalLoopLevel
    gate_type: GateType
    enforcement: EnforcementMode
    blocking: bool  # CI/런타임 진행 차단 여부 (L2 regression=True)
    judge_categories: tuple[str, ...] = ()  # LLM_JUDGE일 때 카테고리당 feedback_key


@dataclass(frozen=True)
class EvaluationContract:
    """capability×{L0/L1/L2/L3} 평가 선언 — 단일 Eval 배치 SSOT (PLAN_33).

    관통원칙 ②(평가=다층불변식)·③(자율도∝결정론)의 배치 규칙. 불변식: L0/L1 layer는
    gate_type=CODE + enforcement=DETERMINISTIC_BLOCK 1개 이상 의무(안쪽 결정론 필수).
    L2/L3는 LLM_JUDGE/HITL 허용. 필드 정의는 ports.py, 임계·promotion 값은 PLAN_11 §8,
    layer 값·불변식 *검증 센서*는 PLAN_33이 소유. 여기는 *_ref만 보유(필드 복제 금지).
    """

    capability: str
    rubric_registry_ref: str  # EvalRubricRegistry.capability 바인딩
    layers: tuple[EvalLayerSpec, ...]
    holdout_dataset_ref: str  # HoldoutDatasetRef.sha_ref (L2 offline eval data)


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


@runtime_checkable
class AutomationInbox(Protocol):
    """트리아지 인박스 — 자동 발동 결과를 사장 검토 큐로 (PLAN_33 갭 ④).

    자동 제출 금지 불변식(T3): agent는 staging/인박스까지만, commit은 사람.
    run_id + tenant scope로 격리. 구현은 infrastructure(StateRepository backing)/PLAN_07.
    """

    def enqueue(
        self, *, automation_id: str, run_id: str, scope: TenantScope, summary_ref: str
    ) -> None: ...
    def list_pending(self, scope: TenantScope) -> list[Row]: ...
