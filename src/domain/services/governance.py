"""Pure governance rules for PLAN_66 GOV-01~03.

The domain layer keeps the decision vocabulary small and provider-neutral.  It
does not contain legal wording, retention durations, storage SDKs, or SQL.  A
caller must supply an approved reference/digest and an explicit legal-hold
decision before infrastructure can persist or execute a request.

2026-10-07 PLAN_70: the GOV-01 consent-event fold (`ConsentEvent`, `ConsentProjection`,
`fold_consent_events`, `validate_consent_transition`) was removed because nothing called it.
The current consent decision is computed by the SQL view `current_consent_records` (0125).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from src.domain.errors import IllegalTransition, InvalidValue


class GovernanceConflict(IllegalTransition):
    """A governance request or its source evidence no longer matches."""


ConsentEventType = Literal["granted", "revoked", "objected"]

ALLOWED_MANIFEST_KINDS: frozenset[str] = frozenset(
    {
        "grant_application_sources",
        "store_profile",
        "staff",
        "attendance",
        "sales",
        # P71-F050: 점주가 올린 매출 파일의 원본 바이트와 행별 결과(원본 파일은 반환 파일에서 제외).
        "sales_file_import_batches",
        # P71-F024: 점주가 입력한 정산서와 은행 입금 원장.
        "settlement_ledger_entries",
        "tax_handoff_originals",
        "tax_handoff_original_storage_attempts",
        "tax_handoff_document_sources",
        "tax_handoff_recipients",
        "tax_handoff_recipient_revocations",
        "tax_handoff_evidence_policies",
        "tax_handoff_evidence_links",
        "tax_handoff_evidence_link_changes",
        "tax_handoff_packets",
        "tax_handoff_packet_approvals",
        "tax_handoff_owner_reports",
        "notification_reminder_attempts",
        # P71-F060: 근무표 이견·답변, 필요 인원 이력, 직접 입력 근태. 모두 추가만 가능한 원장이다.
        "schedule_participant_objections",
        "schedule_objection_responses",
        "store_staffing_demand_versions",
        "attendance_manual_entries",
        "inventory",
        "orders",
        "forecasts",
        "campaigns",
        "reviews",
        "operations",
        "operation_evidence",
        "knowledge_original",
        "knowledge_derived",
        "pos_connection",
        "runtime_runs",
        "runtime_checkpoints",
        "telemetry",
        "redacted_summaries",
        # PLAN_68 R68-16: new manager conversation, memory, work and case records.
        "manager_conversations",
        "manager_intents",
        "manager_cases",
        "manager_memory",
        "agent_workspace",
    }
)

ALLOWED_PURGE_KINDS: frozenset[str] = frozenset(
    {
        "grant_application_sources",
        "standard_source_withdrawals",
        "knowledge_original",
        "knowledge_derived",
        "knowledge_index",
        "runtime_checkpoint",
        "trace",
        "backup",
        "store_profile",
        "staff",
        "attendance",
        "sales",
        "sales_file_import_batches",
        "settlement_ledger_entries",
        "tax_handoff_originals",
        "tax_handoff_original_storage_attempts",
        "tax_handoff_document_sources",
        "tax_handoff_recipients",
        "tax_handoff_recipient_revocations",
        "tax_handoff_evidence_policies",
        "tax_handoff_evidence_links",
        "tax_handoff_evidence_link_changes",
        "tax_handoff_packets",
        "tax_handoff_packet_approvals",
        "tax_handoff_owner_reports",
        "notification_reminder_attempts",
        # P71-F061: 추가만 가능한 원장이라 로컬 삭제 실행기가 없다. 보존 검토로 보류된다.
        "schedule_participant_objections",
        "schedule_objection_responses",
        "store_staffing_demand_versions",
        "attendance_manual_entries",
        "inventory",
        "orders",
        "forecasts",
        "campaigns",
        "reviews",
        "operations",
        "operation_evidence",
        "pos_connection",
        "runtime_run",
        "telemetry",
        "redacted_summary",
        # PLAN_68 R68-16: new manager records. Which of them are deleted and which stay
        # under retention review is decided by the infrastructure executor, not here.
        "manager_conversation",
        "manager_intent",
        "manager_case",
        "manager_case_note",
        "manager_operational_output",
        "manager_memory",
        "agent_workspace",
    }
)


@dataclass(frozen=True)
class PurgeCounts:
    """Reconciliation counts; every item must land in exactly one bucket."""

    completed: int
    held: int
    failed: int
    pending: int
    total: int

    def __post_init__(self) -> None:
        values = (self.completed, self.held, self.failed, self.pending, self.total)
        if any(type(value) is not int or value < 0 for value in values):
            raise InvalidValue("purge reconciliation counts must be non-negative integers")
        if self.completed + self.held + self.failed + self.pending != self.total:
            raise InvalidValue("purge reconciliation buckets must sum to total")

    @property
    def status(self) -> Literal["completed", "partial", "failed"]:
        if self.failed > 0 and self.completed == 0 and self.held == 0:
            return "failed"
        if self.failed > 0 or self.pending > 0 or self.held > 0:
            return "partial"
        return "completed"


def validate_digest(value: str, *, field: str = "digest") -> str:
    """Accept only a lowercase SHA-256 digest supplied by an approver."""

    normalized = value.strip()
    if len(normalized) != 64 or any(char not in "0123456789abcdef" for char in normalized):
        raise InvalidValue(f"{field} must be a lowercase SHA-256 digest")
    return normalized


def validate_reference(value: str, *, field: str) -> str:
    normalized = value.strip()
    if not normalized or len(normalized) > 500:
        raise InvalidValue(f"{field} must be a bounded non-empty reference")
    return normalized


def normalize_kinds(values: Sequence[str], *, allowed: frozenset[str]) -> tuple[str, ...]:
    normalized = tuple(dict.fromkeys(value.strip() for value in values))
    if not normalized or any(not value for value in normalized):
        raise InvalidValue("at least one non-empty resource kind is required")
    unknown = sorted(set(normalized) - allowed)
    if unknown:
        raise InvalidValue(f"unsupported governance resource kind: {unknown[0]}")
    return normalized


def counts_for_statuses(statuses: Iterable[str]) -> PurgeCounts:
    values = tuple(statuses)
    allowed = {"pending", "completed", "held", "failed", "skipped"}
    if any(status not in allowed for status in values):
        raise InvalidValue("unknown purge item status")
    completed = sum(status in {"completed", "skipped"} for status in values)
    held = sum(status == "held" for status in values)
    failed = sum(status == "failed" for status in values)
    pending = sum(status == "pending" for status in values)
    return PurgeCounts(
        completed=completed,
        held=held,
        failed=failed,
        pending=pending,
        total=len(values),
    )


def require_transition(current: str, expected: set[str], target: str) -> None:
    if current not in expected:
        raise IllegalTransition(f"governance transition {current!r} -> {target!r} is not allowed")


__all__ = [
    "ALLOWED_MANIFEST_KINDS",
    "ALLOWED_PURGE_KINDS",
    "ConsentEventType",
    "PurgeCounts",
    "counts_for_statuses",
    "normalize_kinds",
    "require_transition",
    "validate_digest",
    "validate_reference",
]
