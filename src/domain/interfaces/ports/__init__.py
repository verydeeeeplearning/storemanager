"""도메인 포트(계약) — PLAN_01 Phase 1 'contract-first' ADR.

capability(PLAN_03~05)·infrastructure가 의존할 **단일 표면**. 구체 구현은 import하지 않는다.
이 패키지는 '계약'이므로 RED 단계에서도 존재한다(시그니처는 안정, 구현은 src/infrastructure가 채움).

단일 import 표면 = 이 패키지(`src.domain.interfaces.ports`) — 물리 파일은 주제별 하위 모듈
(common·runtime_control·policy·state_runtime·model_gateway·tool_execution·eval_automation·
knowledge·inner_agent·adapters)로 분할돼 있고, 모든 public 이름은 여기서 명시적으로 재수출된다.
소비자는 계속 `from src.domain.interfaces.ports import X`로 import한다(진단 #23).

출처: PLAN_01 §4 Phase1, SPEC §4(tool)·§5(권한)·§7(state)·§6(OKF).

계약(신규/변경) = 단일 PR 동기화 (HARNESS_PROTOCOL §5):
  1. 이 패키지(src/domain/interfaces/ports/) — 계약 표면(재수출 = __init__.py)
  2. test/unit/domain/test_runtime_contracts.py — exact-field/enum parity sentinel(상시 GREEN)
  3. TESTING.md — RED 인벤토리/마커 정책(해당 시)
포트를 바꾸면 세 곳을 같은 PR에서 갱신한다. PLAN_33(EDD×Loop) 합성 계약도 동일.
동작(threshold·enforcement·sink 호출)은 ports가 소유하지 않는다 — PLAN_11/27/29 참조.
"""

from src.domain.interfaces.ports.adapters import (
    HandoffResult,
    InquiryPort,
    InquiryResult,
    InquiryThread,
    LaborerHandoff,
    LaborerOutsourcingPort,
    NotifyPort,
    StoragePort,
)
from src.domain.interfaces.ports.assistant import (
    AnswerPhrasingPort,
    CaseRef,
    ClassifiedIntent,
    MenuCostLine,
    ObservationStatus,
    QueryIntent,
    QueryIntentClassifierPort,
    QueryScope,
    ReadResult,
    StoreMarginRate,
    StoreQueryReaderPort,
    StoreRef,
)
from src.domain.interfaces.ports.billing import (
    ChargeOutcome,
    PaymentChargeGatewayPort,
    PaymentChargeOutcome,
    PaymentChargeResult,
    RecurringChargeGatewayPort,
)
from src.domain.interfaces.ports.capability_runtime import DecideResult
from src.domain.interfaces.ports.common import (
    ApprovalRequestId,
    CommitResult,
    Diff,
    InjectionPolicy,
    OKFConcept,
    OKFRef,
    Payload,
    PendingWriteId,
    Row,
    UserRef,
)
from src.domain.interfaces.ports.declaration_inbox import DeclarationInboxPort
from src.domain.interfaces.ports.document_revision import DocumentRevisionPort
from src.domain.interfaces.ports.eval_automation import (
    Automation,
    AutomationInbox,
    EnforcementMode,
    EvalBacktestRun,
    EvalLayerSpec,
    EvalLoopLevel,
    EvalRubricRegistry,
    EvaluationContract,
    EvaluatorVersion,
    FeedbackFlywheelEntry,
    GateType,
    HoldoutDatasetRef,
    JudgeCalibrationReport,
    JudgeVerdict,
    PromotionProposal,
    ReviewJob,
    TriggerKind,
    TriggerSpec,
)
from src.domain.interfaces.ports.knowledge import (
    KnowledgeContext,
    KnowledgeIngestionPort,
    OKFPort,
    OKFSearchResult,
)
from src.domain.interfaces.ports.manager_conversations import (
    ManagerConversationAccessPort,
    ManagerConversationRepositoryPort,
    ManagerConversationStorePort,
    ManagerMessageProcessingPort,
)
from src.domain.interfaces.ports.manager_instruction_conflicts import (
    REASSIGN_ACTION,
    CaseReassignCommand,
    CaseReassignRequest,
    ManagerInstructionConflictPort,
    ReassignHead,
    ReassignHeadState,
)
from src.domain.interfaces.ports.manager_intelligence import ManagerIntelligencePort
from src.domain.interfaces.ports.manager_intent_acceptance import (
    ManagerIntentAcceptancePort,
)
from src.domain.interfaces.ports.manager_intent_families import (
    ManagerIntentFamilyRepositoryPort,
)
from src.domain.interfaces.ports.manager_intents import ManagerIntentRepositoryPort
from src.domain.interfaces.ports.manager_interpretations import (
    ManagerInterpretationRepositoryPort,
)
from src.domain.interfaces.ports.manager_message_input import (
    ManagerMessageInputSourcePort,
)
from src.domain.interfaces.ports.manager_message_item_results import (
    ManagerMessageItemResultsPort,
)
from src.domain.interfaces.ports.manager_message_run_handoff import (
    ManagerMessageRunHandoffPort,
)
from src.domain.interfaces.ports.manager_message_settlement import (
    ManagerMessageSettlementPort,
)
from src.domain.interfaces.ports.manager_plan_results import ManagerPlanResultsPort
from src.domain.interfaces.ports.manager_plan_source import ManagerPlanSourcePort
from src.domain.interfaces.ports.manager_reassessment import ManagerReassessmentSourcePort
from src.domain.interfaces.ports.manager_responsibilities import (
    ManagerDecisionRepositoryPort,
    ManagerEventRepositoryPort,
    ManagerRepositoryActor,
    ManagerResponsibilityRepositoryPort,
)
from src.domain.interfaces.ports.manager_wakeups import (
    MAX_ATTENTION_RECOVERY_ATTEMPTS,
    MAX_ATTENTION_RECOVERY_BACKOFF_SECONDS,
    AttentionRecoveryPolicy,
    DueWakeup,
    ManagerRecheckHandoverPort,
    ManagerRecheckRunPort,
    ManagerRecheckTargetPort,
    ManagerWakeupClaimsPort,
    ManagerWakeupRunPort,
    ManagerWakeupTargetPort,
    RecheckTarget,
    ResponsibilityRoundTarget,
)
from src.domain.interfaces.ports.manager_work_evidence import ManagerWorkEvidencePort
from src.domain.interfaces.ports.model_gateway import (
    AgentContextProjection,
    AgentDecision,
    AuditSink,
    ContextFact,
    EmbeddingResult,
    ModelBudgetLedger,
    ModelBudgetReservation,
    ModelDecision,
    ModelGatewayPort,
    ModelRequest,
    ModelResult,
    ModelToolCall,
    ModelUsage,
)
from src.domain.interfaces.ports.onboarding import (
    AuthDirectoryPort,
    MapCandidate,
    MapSearchPort,
    PaymentGatewayPort,
    PaymentOutcome,
    PaymentRegistration,
    PaymentSetup,
)
from src.domain.interfaces.ports.policy import (
    PolicySnapshot,
    PolicySnapshotRef,
    PrivacyDecision,
)
from src.domain.interfaces.ports.runtime_control import (
    DEFAULT_HITL_APPROVAL_TIMEOUT_MS,
    HITL_APPROVAL_TIMEOUT_KEY,
    MAX_HITL_APPROVAL_TIMEOUT_MS,
    MIN_HITL_APPROVAL_TIMEOUT_MS,
    UNPINNED_NO_GRAPH,
    ActionRiskTier,
    CallerIdentity,
    ExecutionPin,
    InvocationRef,
    RetryPolicy,
    RuntimeControlKnobs,
    RuntimeIdentity,
    TerminationReason,
    TimeoutPolicy,
    TokenBudget,
)
from src.domain.interfaces.ports.schedule_acknowledgements import (
    ScheduleAcknowledgementPort,
)
from src.domain.interfaces.ports.sense import Observation, RunContext, SensorPort
from src.domain.interfaces.ports.state_runtime import (
    ApprovalDecisionReader,
    BudgetLedger,
    Checkpointer,
    Clock,
    FailureEnvelope,
    ObservabilityEnvelope,
    PolicyProviderPort,
    RenderedResultStore,
    RunStateStore,
    RuntimeState,
    RunTransition,
    StateRepository,
    SubagentRuntimeManifest,
    TenantScope,
)
from src.domain.interfaces.ports.tool_execution import (
    ImageSanitizerPort,
    Outbox,
    PreparedToolCall,
    SandboxLimits,
    SandboxPort,
    SandboxRequest,
    SandboxResult,
    SanitizedImage,
    SideEffectJob,
    ToolCallEnvelope,
    ToolDecision,
    ToolDecisionKind,
    ToolPolicyGateway,
    ToolRegistryPort,
    ToolResult,
    ToolSpec,
    VisionEvaluator,
)
from src.domain.interfaces.ports.work_plan import (
    ConfirmationCandidatesPort,
    DeclarationDistributionPort,
    DocumentGroundingReaderPort,
    GroundingRepositoryPort,
    GroundingWriterPort,
    IndustryDefaultsPort,
    InFlightSessionPort,
    ObservationSeriesPort,
    StandardConfirmationPort,
    StandardRevisionReviewPort,
    WorkItemRef,
    WorkPlanRepositoryPort,
    WorkPlanWriterPort,
)
from src.domain.interfaces.ports.work_plan_authoring import (
    AuthoringIdentity,
    WorkPlanAuthoringPort,
)
from src.domain.interfaces.ports.workflow import WorkflowBinding
from src.domain.value_objects.driver_data import (
    DeliveryResult,
    SalesSnapshot,
    VisionJudgment,
)
from src.domain.value_objects.executable_digest import require_executable_digest
from src.domain.value_objects.knowledge import (
    DocumentRef,
    IngestStatus,
)
from src.domain.value_objects.model import ModelPurpose

__all__ = [
    "AttentionRecoveryPolicy",
    "MAX_ATTENTION_RECOVERY_ATTEMPTS",
    "MAX_ATTENTION_RECOVERY_BACKOFF_SECONDS",
    "DueWakeup",
    "ManagerRecheckHandoverPort",
    "ManagerRecheckRunPort",
    "ManagerRecheckTargetPort",
    "ManagerWakeupClaimsPort",
    "ManagerWakeupRunPort",
    "ManagerWakeupTargetPort",
    "RecheckTarget",
    "ResponsibilityRoundTarget",
    "ManagerConversationAccessPort",
    "ManagerConversationStorePort",
    "ManagerIntentRepositoryPort",
    "ManagerIntentAcceptancePort",
    "ManagerIntentFamilyRepositoryPort",
    "ManagerInstructionConflictPort",
    "CaseReassignCommand",
    "CaseReassignRequest",
    "ReassignHead",
    "ReassignHeadState",
    "REASSIGN_ACTION",
    "ManagerIntelligencePort",
    "ManagerReassessmentSourcePort",
    "ManagerMessageInputSourcePort",
    "ManagerInterpretationRepositoryPort",
    "ManagerWorkEvidencePort",
    "ManagerPlanSourcePort",
    "ManagerPlanResultsPort",
    "ManagerConversationRepositoryPort",
    "ManagerMessageProcessingPort",
    "ManagerMessageRunHandoffPort",
    "ManagerMessageSettlementPort",
    "ManagerMessageItemResultsPort",
    "ManagerResponsibilityRepositoryPort",
    "ManagerDecisionRepositoryPort",
    "ManagerEventRepositoryPort",
    "ManagerRepositoryActor",
    "DocumentRevisionPort",
    "AnswerPhrasingPort",
    "DecideResult",
    "ActionRiskTier",
    "AgentContextProjection",
    "AgentDecision",
    "ApprovalDecisionReader",
    "ApprovalRequestId",
    "AuditSink",
    "AuthDirectoryPort",
    "AuthoringIdentity",
    "Automation",
    "AutomationInbox",
    "BudgetLedger",
    # PLAN_55 Phase 5.B — 대화 표면 read model (SPEC_에이전트_대화표면_v2 §8)
    "CaseRef",
    "ClassifiedIntent",
    "MenuCostLine",
    "ObservationStatus",
    "QueryIntent",
    "QueryIntentClassifierPort",
    "QueryScope",
    "ReadResult",
    "StoreMarginRate",
    "StoreQueryReaderPort",
    "StoreRef",
    "Checkpointer",
    "ChargeOutcome",
    "Clock",
    "CommitResult",
    "ContextFact",
    "DEFAULT_HITL_APPROVAL_TIMEOUT_MS",
    "DeliveryResult",
    "Diff",
    "DocumentRef",
    "EmbeddingResult",
    "EnforcementMode",
    "EvalBacktestRun",
    "EvalLayerSpec",
    "EvalLoopLevel",
    "EvalRubricRegistry",
    "EvaluationContract",
    "EvaluatorVersion",
    "FailureEnvelope",
    "FeedbackFlywheelEntry",
    "GateType",
    "HITL_APPROVAL_TIMEOUT_KEY",
    "HandoffResult",
    "HoldoutDatasetRef",
    "ImageSanitizerPort",
    "IngestStatus",
    "InjectionPolicy",
    "InquiryPort",
    "InquiryResult",
    "InquiryThread",
    "JudgeCalibrationReport",
    "JudgeVerdict",
    "KnowledgeContext",
    "KnowledgeIngestionPort",
    "LaborerHandoff",
    "LaborerOutsourcingPort",
    "MAX_HITL_APPROVAL_TIMEOUT_MS",
    "MIN_HITL_APPROVAL_TIMEOUT_MS",
    "ModelBudgetLedger",
    "ModelBudgetReservation",
    "ModelDecision",
    "ModelGatewayPort",
    "ModelPurpose",
    "ModelRequest",
    "ModelResult",
    "ModelToolCall",
    "ModelUsage",
    "MapCandidate",
    "MapSearchPort",
    "NotifyPort",
    "OKFConcept",
    "OKFPort",
    "OKFRef",
    "OKFSearchResult",
    "ObservabilityEnvelope",
    "Observation",
    "Outbox",
    "Payload",
    "PaymentGatewayPort",
    "PaymentChargeGatewayPort",
    "PaymentChargeOutcome",
    "PaymentChargeResult",
    "PaymentOutcome",
    "PaymentRegistration",
    "PaymentSetup",
    "PendingWriteId",
    "PolicyProviderPort",
    "PolicySnapshot",
    "PolicySnapshotRef",
    "PreparedToolCall",
    "PrivacyDecision",
    "PromotionProposal",
    "RenderedResultStore",
    "RecurringChargeGatewayPort",
    "RetryPolicy",
    "ReviewJob",
    "Row",
    "RunContext",
    "ConfirmationCandidatesPort",
    "DeclarationDistributionPort",
    "DeclarationInboxPort",
    "ScheduleAcknowledgementPort",
    "DocumentGroundingReaderPort",
    "GroundingRepositoryPort",
    "GroundingWriterPort",
    "InFlightSessionPort",
    "IndustryDefaultsPort",
    "ObservationSeriesPort",
    "StandardConfirmationPort",
    "StandardRevisionReviewPort",
    "WorkItemRef",
    "WorkPlanRepositoryPort",
    "WorkPlanAuthoringPort",
    "WorkPlanWriterPort",
    "WorkflowBinding",
    "RunStateStore",
    "RunTransition",
    "RuntimeControlKnobs",
    "RuntimeIdentity",
    "CallerIdentity",
    "ExecutionPin",
    "InvocationRef",
    "UNPINNED_NO_GRAPH",
    "RuntimeState",
    "SalesSnapshot",
    "SandboxLimits",
    "SandboxPort",
    "SandboxRequest",
    "SandboxResult",
    "SanitizedImage",
    "SensorPort",
    "SideEffectJob",
    "StateRepository",
    "StoragePort",
    "SubagentRuntimeManifest",
    "TenantScope",
    "TerminationReason",
    "TimeoutPolicy",
    "TokenBudget",
    "ToolCallEnvelope",
    "ToolDecision",
    "ToolDecisionKind",
    "ToolPolicyGateway",
    "ToolRegistryPort",
    "ToolResult",
    "ToolSpec",
    "TriggerKind",
    "TriggerSpec",
    "UserRef",
    "VisionEvaluator",
    "VisionJudgment",
    "require_executable_digest",
]
