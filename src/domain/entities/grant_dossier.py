"""Ref-only F06 preparation-room aggregate; external submission is never executed."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import UUID

from src.domain.errors import IllegalTransition, InvalidValue


class DossierState(StrEnum):
    MATCHED_CANDIDATE = "matched_candidate"
    FACTS_NEEDED = "facts_needed"
    DOSSIER_RESEARCHING = "dossier_researching"
    DRAFT_READY = "draft_ready"
    READY_FOR_USER_SUBMISSION = "ready_for_user_submission"
    SUBMITTED_MANUALLY = "submitted_manually"
    SUPPLEMENT_REQUESTED = "supplement_requested"
    RESULT_RECORDED = "result_recorded"
    CANCELLED = "cancelled"


def _aware(value: datetime, field: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue(f"{field} must be timezone-aware")


def _uuid(value: str, field: str) -> None:
    try:
        canonical = str(UUID(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise InvalidValue(f"{field} must be a canonical UUID") from exc
    if canonical != value:
        raise InvalidValue(f"{field} must be a canonical UUID")


def _ref(value: str, field: str, *, prefixes: tuple[str, ...]) -> None:
    if not value or len(value) > 500 or not value.startswith(prefixes):
        raise InvalidValue(f"{field} is not an admitted opaque ref")


@dataclass(frozen=True)
class DossierQuestion:
    field: str
    reason: str
    expected_schema_ref: str
    answer_ref: str | None = None

    def __post_init__(self) -> None:
        if not self.field or len(self.field) > 100:
            raise InvalidValue("question field is invalid")
        if not self.reason or len(self.reason) > 500:
            raise InvalidValue("question reason is invalid")
        _ref(
            self.expected_schema_ref,
            "expected_schema_ref",
            prefixes=("safe-fact-schema:",),
        )
        if self.answer_ref is not None:
            _ref(self.answer_ref, "answer_ref", prefixes=("safe-fact:",))


@dataclass(frozen=True)
class DossierDocumentCandidate:
    document_ref: str
    purpose: str
    observed_at: datetime
    selected_at: datetime | None = None
    selected_by: str | None = None

    def __post_init__(self) -> None:
        _ref(
            self.document_ref,
            "document_ref",
            prefixes=("document:approved:",),
        )
        if not self.purpose or len(self.purpose) > 500:
            raise InvalidValue("document purpose is invalid")
        _aware(self.observed_at, "document observed_at")
        if self.selected_at is not None:
            _aware(self.selected_at, "document selected_at")
            if not self.selected_by:
                raise InvalidValue("selected document requires selected_by")


@dataclass(frozen=True)
class DossierArtifact:
    version: int
    content_ref: str
    schema_version: str
    field_evidence_map: tuple[tuple[str, str], ...]
    citations: tuple[str, ...]
    unresolved_conflicts: tuple[str, ...]
    policy_snapshot_ref: str

    def __post_init__(self) -> None:
        if self.version < 1:
            raise InvalidValue("artifact version must be positive")
        _ref(self.content_ref, "content_ref", prefixes=("artifact:dossier:",))
        if not self.schema_version or len(self.schema_version) > 200:
            raise InvalidValue("artifact schema version is invalid")
        if not self.field_evidence_map:
            raise InvalidValue("artifact requires field evidence")
        fields: set[str] = set()
        for field, evidence_ref in self.field_evidence_map:
            if not field or field in fields:
                raise InvalidValue("artifact field evidence must be unique")
            fields.add(field)
            _ref(evidence_ref, "field evidence", prefixes=("safe-fact:", "document:approved:"))
        if not self.citations:
            raise InvalidValue("artifact requires official citations")
        for citation in self.citations:
            parsed = urlsplit(citation)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise InvalidValue("artifact citation must be an absolute HTTP(S) URL")
        if any(not item or len(item) > 500 for item in self.unresolved_conflicts):
            raise InvalidValue("artifact conflict is invalid")
        _ref(
            self.policy_snapshot_ref,
            "policy_snapshot_ref",
            prefixes=("policy-snapshot:",),
        )


@dataclass(frozen=True)
class SubmissionAttestation:
    submitted_by: str
    submitted_at: datetime
    portal: str
    receipt_or_reference: str
    attachment_refs: tuple[str, ...]
    manual: Literal[True] = True

    def __post_init__(self) -> None:
        if not self.submitted_by or len(self.submitted_by) > 200:
            raise InvalidValue("submitted_by is invalid")
        _aware(self.submitted_at, "submitted_at")
        if not self.portal or len(self.portal) > 200:
            raise InvalidValue("portal is invalid")
        if not self.receipt_or_reference or len(self.receipt_or_reference) > 500:
            raise InvalidValue("manual submission reference is required")
        for item in self.attachment_refs:
            _ref(item, "submission attachment", prefixes=("document:approved:",))
        if self.manual is not True:
            raise InvalidValue("submission attestation must remain manual")


@dataclass(frozen=True)
class DossierCase:
    case_id: str
    tenant_id: str
    store_id: str
    opportunity_id: str
    opportunity_version: str
    deadline: datetime
    state: DossierState
    missing_facts: tuple[str, ...]
    questions: tuple[DossierQuestion, ...]
    document_candidates: tuple[DossierDocumentCandidate, ...]
    safe_fact_refs: tuple[tuple[str, str], ...]
    deep_agent_job_ref: str | None
    artifacts: tuple[DossierArtifact, ...]
    submission_attestation: SubmissionAttestation | None
    supplement_refs: tuple[str, ...]
    version: int
    created_at: datetime
    updated_at: datetime

    @classmethod
    def create(
        cls,
        *,
        case_id: str,
        tenant_id: str,
        store_id: str,
        opportunity_id: str,
        opportunity_version: str,
        deadline: datetime,
        missing_facts: tuple[str, ...],
        questions: tuple[DossierQuestion, ...],
        document_candidates: tuple[DossierDocumentCandidate, ...],
        now: datetime,
    ) -> DossierCase:
        _uuid(case_id, "case_id")
        _uuid(tenant_id, "tenant_id")
        _uuid(store_id, "store_id")
        _uuid(opportunity_id, "opportunity_id")
        if len(opportunity_version) != 64 or any(
            character not in "0123456789abcdef" for character in opportunity_version
        ):
            raise InvalidValue("opportunity_version must be a sha256 digest")
        _aware(deadline, "deadline")
        _aware(now, "now")
        if deadline <= now:
            raise InvalidValue("dossier deadline must be in the future")
        if len(set(missing_facts)) != len(missing_facts):
            raise InvalidValue("missing facts must be unique")
        question_fields = {question.field for question in questions}
        if not set(missing_facts).issubset(question_fields):
            raise InvalidValue("every missing fact requires a question")
        return cls(
            case_id,
            tenant_id,
            store_id,
            opportunity_id,
            opportunity_version,
            deadline,
            DossierState.FACTS_NEEDED if missing_facts else DossierState.MATCHED_CANDIDATE,
            missing_facts,
            questions,
            document_candidates,
            (),
            None,
            (),
            None,
            (),
            1,
            now,
            now,
        )

    @property
    def external_effect_count(self) -> Literal[0]:
        return 0

    @property
    def provider_receipt_confirmed(self) -> Literal[False]:
        return False

    def _advance(self, now: datetime, **changes: Any) -> DossierCase:
        _aware(now, "now")
        if now < self.updated_at:
            raise InvalidValue("dossier time cannot move backwards")
        return replace(self, version=self.version + 1, updated_at=now, **changes)

    def answer_fact(
        self, *, field: str, safe_fact_ref: str, actor_id: str, now: datetime
    ) -> DossierCase:
        return self.answer_facts(
            facts=((field, safe_fact_ref),), actor_id=actor_id, now=now
        )

    def answer_facts(
        self,
        *,
        facts: tuple[tuple[str, str], ...],
        actor_id: str,
        now: datetime,
    ) -> DossierCase:
        if self.state not in {DossierState.FACTS_NEEDED, DossierState.SUPPLEMENT_REQUESTED}:
            raise IllegalTransition("dossier is not accepting fact answers")
        if not actor_id or len(actor_id) > 200:
            raise InvalidValue("answer actor is invalid")
        if not facts or len({field for field, _ in facts}) != len(facts):
            raise InvalidValue("fact answers must be non-empty and field-unique")
        missing = set(self.missing_facts)
        for field, safe_fact_ref in facts:
            if field not in missing:
                raise InvalidValue("field is not currently missing")
            _ref(safe_fact_ref, "safe_fact_ref", prefixes=("safe-fact:",))
        answered = dict(facts)
        questions = tuple(
            replace(question, answer_ref=answered[question.field])
            if question.field in answered
            else question
            for question in self.questions
        )
        remaining = tuple(item for item in self.missing_facts if item not in answered)
        refs = tuple((*self.safe_fact_refs, *facts))
        return self._advance(
            now,
            questions=questions,
            missing_facts=remaining,
            safe_fact_refs=refs,
            state=(
                DossierState.FACTS_NEEDED
                if remaining
                else DossierState.MATCHED_CANDIDATE
            ),
        )

    def select_document(
        self, *, document_ref: str, actor_id: str, now: datetime
    ) -> DossierCase:
        if self.state not in {
            DossierState.FACTS_NEEDED,
            DossierState.MATCHED_CANDIDATE,
            DossierState.SUPPLEMENT_REQUESTED,
        }:
            raise IllegalTransition("dossier document selection is closed")
        if not actor_id or len(actor_id) > 200:
            raise InvalidValue("document selector is invalid")
        if document_ref not in {item.document_ref for item in self.document_candidates}:
            raise InvalidValue("document is not an approved candidate")
        candidates = tuple(
            replace(item, selected_at=now, selected_by=actor_id)
            if item.document_ref == document_ref
            else item
            for item in self.document_candidates
        )
        return self._advance(now, document_candidates=candidates)

    def start_research(self, *, deep_agent_job_ref: str, now: datetime) -> DossierCase:
        if self.state is not DossierState.MATCHED_CANDIDATE or self.missing_facts:
            raise IllegalTransition("dossier research requires complete safe facts")
        prefix = "deep-agent-job:"
        _ref(deep_agent_job_ref, "deep_agent_job_ref", prefixes=(prefix,))
        _uuid(deep_agent_job_ref.removeprefix(prefix), "deep_agent_job_id")
        return self._advance(
            now,
            state=DossierState.DOSSIER_RESEARCHING,
            deep_agent_job_ref=deep_agent_job_ref,
        )

    def attach_artifact(self, artifact: DossierArtifact, *, now: datetime) -> DossierCase:
        if self.state not in {
            DossierState.DOSSIER_RESEARCHING,
            DossierState.DRAFT_READY,
        }:
            raise IllegalTransition("artifact requires a researching or draft dossier")
        if artifact.version != len(self.artifacts) + 1:
            raise InvalidValue("artifact version must be sequential")
        return self._advance(
            now,
            artifacts=tuple((*self.artifacts, artifact)),
            state=DossierState.DRAFT_READY,
        )

    def mark_ready_for_user_submission(
        self, *, actor_id: str, now: datetime
    ) -> DossierCase:
        if self.state is not DossierState.DRAFT_READY or not self.artifacts:
            raise IllegalTransition("dossier draft is not ready for review")
        if not actor_id or len(actor_id) > 200:
            raise InvalidValue("review actor is invalid")
        latest = self.artifacts[-1]
        if latest.unresolved_conflicts:
            raise IllegalTransition("unresolved conflicts block user submission readiness")
        evidence_fields = {field for field, _ in latest.field_evidence_map}
        if not {field for field, _ in self.safe_fact_refs}.issubset(evidence_fields):
            raise IllegalTransition("every answered fact requires artifact evidence")
        return self._advance(now, state=DossierState.READY_FOR_USER_SUBMISSION)

    def record_manual_submission(
        self, attestation: SubmissionAttestation, *, now: datetime
    ) -> DossierCase:
        if self.state is not DossierState.READY_FOR_USER_SUBMISSION:
            raise IllegalTransition("manual submission requires a reviewed ready dossier")
        if attestation.submitted_at > now:
            raise InvalidValue("manual submission cannot be in the future")
        return self._advance(
            now,
            state=DossierState.SUBMITTED_MANUALLY,
            submission_attestation=attestation,
        )

    def record_supplement_request(
        self,
        *,
        request_ref: str,
        questions: tuple[DossierQuestion, ...] = (),
        now: datetime,
    ) -> DossierCase:
        if self.state is not DossierState.SUBMITTED_MANUALLY:
            raise IllegalTransition("supplement request requires a manual submission")
        _ref(request_ref, "supplement request", prefixes=("manual-supplement:",))
        existing_fields = {question.field for question in self.questions}
        new_fields = tuple(question.field for question in questions)
        if len(set(new_fields)) != len(new_fields) or existing_fields.intersection(new_fields):
            raise InvalidValue("supplement questions must add unique fields")
        return self._advance(
            now,
            state=DossierState.SUPPLEMENT_REQUESTED,
            supplement_refs=tuple((*self.supplement_refs, request_ref)),
            questions=tuple((*self.questions, *questions)),
            missing_facts=new_fields,
        )

    def record_result(self, *, result_ref: str, now: datetime) -> DossierCase:
        if self.state not in {
            DossierState.SUBMITTED_MANUALLY,
            DossierState.SUPPLEMENT_REQUESTED,
        }:
            raise IllegalTransition("grant result requires a manual submission")
        _ref(result_ref, "grant result", prefixes=("grant-result:",))
        return self._advance(now, state=DossierState.RESULT_RECORDED)

    def cancel(self, *, now: datetime) -> DossierCase:
        if self.state in {
            DossierState.SUBMITTED_MANUALLY,
            DossierState.RESULT_RECORDED,
            DossierState.CANCELLED,
        }:
            raise IllegalTransition("dossier cannot be cancelled in its current state")
        return self._advance(now, state=DossierState.CANCELLED)
