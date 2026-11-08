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
    LaborerHandoff,
    LaborerOutsourcingPort,
    NotifyPort,
    StoragePort,
)
from src.domain.interfaces.ports.application_source import (
    APPLICATION_SOURCE_MAX_BYTES,
    ApplicationSourceCapturePort,
    ApplicationSourceRequest,
    FetchedApplicationSource,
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
from src.domain.interfaces.ports.autonomous_manager_intents import AutonomousManagerIntentsPort
from src.domain.interfaces.ports.billing import (
    ChargeOutcome,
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
    Payload,
    PendingWriteId,
    Row,
    UserRef,
)
from src.domain.interfaces.ports.decision_model import (
    DecisionModelPort,
    DecisionRequest,
    DecisionResult,
    DecisionStatus,
)
from src.domain.interfaces.ports.declaration_inbox import DeclarationInboxPort
from src.domain.interfaces.ports.document_revision import DocumentRevisionPort
from src.domain.interfaces.ports.eval_automation import (
    Automation,
    EvalBacktestRun,
    FeedbackFlywheelEntry,
    HoldoutDatasetRef,
    JudgeVerdict,
    PromotionProposal,
    TriggerKind,
    TriggerSpec,
)
from src.domain.interfaces.ports.feature_evaluation import (
    EvalCandidateManifestV1,
    FeatureEvalCaseV1,
    FeatureEvalObservationV1,
    OracleResult,
)
from src.domain.interfaces.ports.feature_evaluation import (
    EvaluationScope as FeatureEvaluationScope,
)
from src.domain.interfaces.ports.feature_evaluation import (
    OracleStatus as FeatureOracleStatus,
)
from src.domain.interfaces.ports.feature_evaluation import (
    require_digest as require_feature_eval_digest,
)
from src.domain.interfaces.ports.feature_evaluation import (
    require_ref as require_feature_eval_ref,
)
from src.domain.interfaces.ports.feature_evaluation import (
    require_tuple as require_feature_eval_tuple,
)
from src.domain.interfaces.ports.knowledge import (
    KnowledgeIngestionPort,
    OKFPort,
    OKFSearchResult,
)
from src.domain.interfaces.ports.manager_activity import ManagerActivityReadPort
from src.domain.interfaces.ports.manager_agent_action_choices import ManagerAgentActionChoicesPort
from src.domain.interfaces.ports.manager_agent_attestations import ManagerCompletionConfirmationPort
from src.domain.interfaces.ports.manager_agent_followup import (
    ManagerAgentCaseNotesPort,
    ManagerAgentCaseToolsPort,
    ManagerAgentCaseWakeupsPort,
    ManagerAgentHumanAttestationReaderPort,
)
from src.domain.interfaces.ports.manager_agent_operational_output import (
    ManagerAgentOperationalOutputPort,
)
from src.domain.interfaces.ports.manager_agent_operational_sources import (
    ManagerAgentDueAttentionPort,
    ManagerAgentOperationalSourcesPort,
)
from src.domain.interfaces.ports.manager_agent_wakeups import (
    ManagerAgentMessageProcessingPort,
    ManagerAgentMessagesPort,
    ManagerAgentWakeupResult,
    ManagerAgentWakeupsPort,
)
from src.domain.interfaces.ports.manager_conversation_drafts import ManagerConversationDraftsPort
from src.domain.interfaces.ports.manager_conversations import (
    ManagerConversationAccessPort,
    ManagerConversationRepositoryPort,
    ManagerConversationStorePort,
    ManagerMessageProcessingPort,
)
from src.domain.interfaces.ports.manager_goal_progress import (
    ManagerGoalProgressReadPort,
    ManagerGoalRoundReadPort,
)
from src.domain.interfaces.ports.manager_interaction import ManagerInteractionPort
from src.domain.interfaces.ports.manager_inventory import ManagerInventoryPort
from src.domain.interfaces.ports.manager_memory import ManagerMemoryRepositoryPort
from src.domain.interfaces.ports.manager_message_input import (
    ManagerMessageInputSourcePort,
)
from src.domain.interfaces.ports.manager_message_run_read import ManagerMessageRunReadPort
from src.domain.interfaces.ports.manager_message_task_commands import ManagerMessageTaskCommandsPort
from src.domain.interfaces.ports.manager_operational_results import ManagerOperationalResultReadPort
from src.domain.interfaces.ports.manager_responsibilities import ManagerRepositoryActor
from src.domain.interfaces.ports.manager_task_feedback import ManagerTaskFeedbackPort
from src.domain.interfaces.ports.manager_wakeups import (
    MAX_ATTENTION_RECOVERY_ATTEMPTS,
    MAX_ATTENTION_RECOVERY_BACKOFF_SECONDS,
    AttentionRecoveryPolicy,
    DueWakeup,
    ManagerWakeupClaimsPort,
)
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
from src.domain.interfaces.ports.operating_instructions import OperatingInstructionRecorderPort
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
from src.domain.interfaces.ports.settlement_ledger import (
    LedgerSlice,
    RecordedEntry,
    SettlementActor,
    SettlementLedgerStore,
)
from src.domain.interfaces.ports.state_runtime import (
    ApprovalDecisionReader,
    FailureEnvelope,
    ObservabilityEnvelope,
    PolicyProviderPort,
    RunStateStore,
    RuntimeState,
    StateRepository,
    SubagentRuntimeManifest,
    TenantScope,
)
from src.domain.interfaces.ports.store_workflow import StoreWorkflowRepositoryPort
from src.domain.interfaces.ports.store_workflow_changes import StoreWorkflowChangesPort
from src.domain.interfaces.ports.store_workflow_evaluator import StoreWorkflowEvaluatorPort
from src.domain.interfaces.ports.store_workflow_trials import StoreWorkflowTrialsPort
from src.domain.interfaces.ports.tax_handoff import (
    TaxHandoffActor,
    TaxHandoffPacketRepository,
    TaxHandoffSource,
)
from src.domain.interfaces.ports.tool_execution import (
    ApprovedOutboxRef,
    ExternalEffect,
    ImageSanitizerPort,
    PreparedToolCall,
    SandboxLimits,
    SandboxPort,
    SandboxRequest,
    SandboxResult,
    SanitizedImage,
    ToolCallEnvelope,
    ToolDecision,
    ToolPolicyGateway,
    ToolRegistryPort,
    ToolResult,
    ToolSpec,
)
from src.domain.interfaces.ports.uploaded_document import (
    DocumentFileMetadata,
    DocumentFilePin,
    DocumentFileReaderPort,
    DocumentReadAccess,
)
from src.domain.interfaces.ports.work_plan import (
    ConfirmationCandidatesPort,
    DeclarationDistributionPort,
    DocumentGroundingReaderPort,
    GroundingRepositoryPort,
    GroundingWriterPort,
    IndustryDefaultsPort,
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
)
from src.domain.value_objects.executable_digest import require_executable_digest
from src.domain.value_objects.knowledge import (
    DocumentRef,
    IngestStatus,
)
from src.domain.value_objects.model import ModelPurpose

__all__ = [
    "StoreWorkflowRepositoryPort",
    "StoreWorkflowTrialsPort",
    "StoreWorkflowEvaluatorPort",
    "StoreWorkflowChangesPort",
    "ManagerInventoryPort",
    "APPLICATION_SOURCE_MAX_BYTES",
    "ApplicationSourceCapturePort",
    "ApplicationSourceRequest",
    "FetchedApplicationSource",
    "DocumentReadAccess",
    "DocumentFileMetadata",
    "DocumentFilePin",
    "DocumentFileReaderPort",
    "LedgerSlice",
    "RecordedEntry",
    "SettlementActor",
    "SettlementLedgerStore",
    "TaxHandoffActor",
    "TaxHandoffPacketRepository",
    "TaxHandoffSource",
    "DecisionModelPort",
    "DecisionRequest",
    "DecisionResult",
    "DecisionStatus",
    "EvalCandidateManifestV1",
    "FeatureEvalCaseV1",
    "FeatureEvalObservationV1",
    "OracleResult",
    "FeatureEvaluationScope",
    "FeatureOracleStatus",
    "require_feature_eval_digest",
    "require_feature_eval_ref",
    "require_feature_eval_tuple",
    "ManagerActivityReadPort",
    "ManagerCompletionConfirmationPort",
    "ManagerAgentCaseToolsPort",
    "ManagerAgentCaseNotesPort",
    "ManagerAgentCaseWakeupsPort",
    "ManagerAgentHumanAttestationReaderPort",
    "ManagerAgentDueAttentionPort",
    "ManagerAgentOperationalSourcesPort",
    "ManagerAgentOperationalOutputPort",
    "ManagerAgentActionChoicesPort",
    "ManagerAgentMessageProcessingPort",
    "ManagerAgentMessagesPort",
    "ManagerAgentWakeupResult",
    "ManagerAgentWakeupsPort",
    "ManagerGoalProgressReadPort",
    "ManagerGoalRoundReadPort",
    "ManagerMemoryRepositoryPort",
    "ManagerInteractionPort",
    "ManagerMessageTaskCommandsPort",
    "ManagerTaskFeedbackPort",
    "ManagerConversationDraftsPort",
    "ManagerOperationalResultReadPort",
    "ManagerMessageRunReadPort",
    "ApprovedOutboxRef",
    "AttentionRecoveryPolicy",
    "MAX_ATTENTION_RECOVERY_ATTEMPTS",
    "MAX_ATTENTION_RECOVERY_BACKOFF_SECONDS",
    "DueWakeup",
    "ManagerWakeupClaimsPort",
    "ManagerConversationAccessPort",
    "ManagerConversationStorePort",
    "AutonomousManagerIntentsPort",
    "OperatingInstructionRecorderPort",
    "ManagerMessageInputSourcePort",
    "ManagerConversationRepositoryPort",
    "ManagerMessageProcessingPort",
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
    "ChargeOutcome",
    "CommitResult",
    "ContextFact",
    "DEFAULT_HITL_APPROVAL_TIMEOUT_MS",
    "DeliveryResult",
    "Diff",
    "DocumentRef",
    "EmbeddingResult",
    "EvalBacktestRun",
    "ExternalEffect",
    "FailureEnvelope",
    "FeedbackFlywheelEntry",
    "HITL_APPROVAL_TIMEOUT_KEY",
    "HandoffResult",
    "HoldoutDatasetRef",
    "ImageSanitizerPort",
    "IngestStatus",
    "InjectionPolicy",
    "JudgeVerdict",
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
    "OKFSearchResult",
    "ObservabilityEnvelope",
    "Observation",
    "Payload",
    "PaymentGatewayPort",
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
    "RecurringChargeGatewayPort",
    "RetryPolicy",
    "Row",
    "RunContext",
    "ConfirmationCandidatesPort",
    "DeclarationDistributionPort",
    "DeclarationInboxPort",
    "ScheduleAcknowledgementPort",
    "DocumentGroundingReaderPort",
    "GroundingRepositoryPort",
    "GroundingWriterPort",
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
    "StateRepository",
    "StoragePort",
    "SubagentRuntimeManifest",
    "TenantScope",
    "TerminationReason",
    "TimeoutPolicy",
    "TokenBudget",
    "ToolCallEnvelope",
    "ToolDecision",
    "ToolPolicyGateway",
    "ToolRegistryPort",
    "ToolResult",
    "ToolSpec",
    "TriggerKind",
    "TriggerSpec",
    "UserRef",
    "require_executable_digest",
]
