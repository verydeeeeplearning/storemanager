"""Framework-free vocabulary for ManagerCase and product projections."""

from enum import StrEnum


class DeliveryEvidenceLevel(StrEnum):
    CONTRACT_ONLY = "CONTRACT_ONLY"
    LOCAL_INTEGRATED = "LOCAL_INTEGRATED"
    HOSTED_VERIFIED = "HOSTED_VERIFIED"
    PILOT_VERIFIED = "PILOT_VERIFIED"
    PRODUCTION_ACTIVE = "PRODUCTION_ACTIVE"


class DataSourceMode(StrEnum):
    LIVE = "LIVE"
    USER_INPUT = "USER_INPUT"
    CSV = "CSV"
    MANUAL_ATTESTATION = "MANUAL_ATTESTATION"
    FIXTURE = "FIXTURE"
    MIXED = "MIXED"


class EffectCapability(StrEnum):
    READ_ONLY = "READ_ONLY"
    PROPOSAL_ONLY = "PROPOSAL_ONLY"
    INTERNAL_WRITE = "INTERNAL_WRITE"
    EXTERNAL_EFFECT = "EXTERNAL_EFFECT"
    BLOCKED = "BLOCKED"


class ExecutionStatus(StrEnum):
    NOT_EXECUTED = "not_executed"
    INTERNAL_APPLIED = "internal_applied"
    WAITING_FOR_FACTS = "waiting_for_facts"
    WAITING_FOR_FEEDBACK = "waiting_for_feedback"
    APPROVAL_REQUIRED = "approval_required"
    APPROVED_QUEUED = "approved_queued"
    READY_FOR_DISPATCH = "ready_for_dispatch"
    DISPATCHED_UNCONFIRMED = "dispatched_unconfirmed"
    PROVIDER_ACCEPTED = "provider_accepted"
    PROVIDER_DELIVERED = "provider_delivered"
    BUSINESS_COMPLETED = "business_completed"
    MANUAL_ATTESTED = "manual_attested"
    OUTCOME_UNKNOWN = "outcome_unknown"
    FAILED_RETRYABLE = "failed_retryable"
    FAILED_TAKEOVER = "failed_takeover"
    EXPIRED_UNEXECUTED = "expired_unexecuted"
    CANCEL_REQUESTED = "cancel_requested"
    CANCEL_CONFIRMED = "cancel_confirmed"


class RetryState(StrEnum):
    NONE = "NONE"
    SCHEDULED = "SCHEDULED"
    EXHAUSTED = "EXHAUSTED"
    MANUAL_REQUIRED = "MANUAL_REQUIRED"


class StatusBasis(StrEnum):
    INTERNAL_STATE = "INTERNAL_STATE"
    APPROVAL = "APPROVAL"
    OUTBOX = "OUTBOX"
    PROVIDER_RECEIPT = "PROVIDER_RECEIPT"
    MANUAL_ATTESTATION = "MANUAL_ATTESTATION"
    COMPLETION_PREDICATE = "COMPLETION_PREDICATE"


class CancelOutcome(StrEnum):
    NONE = "NONE"
    REQUESTED = "REQUESTED"
    CONFIRMED = "CONFIRMED"
    NOT_CANCELLABLE_ALREADY_EXECUTED = "NOT_CANCELLABLE_ALREADY_EXECUTED"
    UNKNOWN = "UNKNOWN"


class NextActionKind(StrEnum):
    APPROVE = "APPROVE"
    CHOOSE = "CHOOSE"
    PROVIDE_FACTS = "PROVIDE_FACTS"
    PROVIDE_FEEDBACK = "PROVIDE_FEEDBACK"
    REVIEW = "REVIEW"
    TAKEOVER = "TAKEOVER"
    NONE = "NONE"


class CaseSeverity(StrEnum):
    NORMAL = "normal"
    INFO = "info"
    ATTENTION = "attention"
    URGENT = "urgent"
    CRITICAL = "critical"


class CaseLifecycle(StrEnum):
    DETECTED = "detected"
    ASSESSING = "assessing"
    PLANNED = "planned"
    AWAITING_APPROVAL = "awaiting_approval"
    EXECUTING = "executing"
    MONITORING = "monitoring"
    RESOLVED = "resolved"
    CANCELLED = "cancelled"
    FAILED = "failed"
    NEEDS_TAKEOVER = "needs_takeover"


class UserAttention(StrEnum):
    NONE = "none"
    DIGEST = "digest"
    DECISION = "decision"
    IMMEDIATE = "immediate"


class CaseOwnerKind(StrEnum):
    AGENT = "agent"
    STAFF = "staff"
    STORE_MANAGER = "store_manager"
    HQ_ADMIN = "hq_admin"
    OWNER = "owner"
    SCOPED_SPECIALIST = "scoped_specialist"
    EXTERNAL = "external"
