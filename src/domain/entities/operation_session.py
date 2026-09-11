"""F02 version-frozen open/close operation session contracts.

The aggregate owns only deterministic local state.  Uploads, vision judgments,
notifications, and scheduler execution stay behind the existing Store OS ports.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
from enum import StrEnum
from hashlib import sha256
from json import dumps
from typing import TYPE_CHECKING, Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.domain.errors import IllegalTransition, InvalidValue

if TYPE_CHECKING:
    # WorkPlan already imports item definitions here. Type-only import keeps
    # that runtime dependency one-way while accepting both validated entities.
    from src.domain.entities.work_plan import WorkPlan


class OperationKind(StrEnum):
    OPEN = "open"
    CLOSE = "close"


class OperationSessionState(StrEnum):
    SCHEDULED = "scheduled"
    OPEN = "open"
    COLLECTING = "collecting"
    ASSESSING = "assessing"
    EXCEPTION = "exception"
    CLOSED = "closed"
    CANCELLED = "cancelled"


class OperationItemStatus(StrEnum):
    DONE = "done"
    MISSING = "missing"
    UNCERTAIN = "uncertain"
    REJECTED = "rejected"
    WAIVED = "waived"


class OperationDependenciesUnresolved(IllegalTransition):
    """The frozen item's predecessors have not satisfied the completion contract."""


#: 🔒 **"예외" 의 정의는 여기 하나다.** 세션 상세(`exception_item_ids`)와 목록 요약이 둘 다
#: 이 집합을 읽는다. 각자 적으면 같은 세션이 목록에서는 정상이고 상세에서는 예외가 될 수
#: 있고, 그 어긋남은 오류가 아니라 **조용한 불일치**라 아무도 알아채지 못한다.
EXCEPTION_ITEM_STATUSES: frozenset[OperationItemStatus] = frozenset(
    {
        OperationItemStatus.MISSING,
        OperationItemStatus.UNCERTAIN,
        OperationItemStatus.REJECTED,
    }
)


class EvidenceKind(StrEnum):
    CHECK = "check"
    PHOTO = "photo"
    TEXT = "text"
    ACKNOWLEDGMENT = "acknowledgment"


def _uuid(value: str, field: str) -> None:
    try:
        canonical = str(UUID(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise InvalidValue(f"{field} must be a canonical UUID") from exc
    if canonical != value:
        raise InvalidValue(f"{field} must be a canonical UUID")


def _text(value: str, field: str, *, maximum: int = 500) -> None:
    if not value.strip() or len(value) > maximum:
        raise InvalidValue(f"{field} is invalid")


def _aware(value: datetime, field: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue(f"{field} must be timezone-aware")


def _ref(value: str, field: str) -> None:
    if not value or len(value) > 500 or ":" not in value:
        raise InvalidValue(f"{field} must be an opaque reference")


@dataclass(frozen=True)
class OperationEvidenceRule:
    allowed_kinds: tuple[EvidenceKind, ...]
    minimum_count: int
    acknowledgment_required: bool = False

    def __post_init__(self) -> None:
        if not self.allowed_kinds or len(set(self.allowed_kinds)) != len(self.allowed_kinds):
            raise InvalidValue("evidence kinds must be non-empty and unique")
        if self.minimum_count < 0 or self.minimum_count > 20:
            raise InvalidValue("evidence minimum_count is outside the admitted range")
        if self.acknowledgment_required and EvidenceKind.ACKNOWLEDGMENT not in self.allowed_kinds:
            raise InvalidValue("acknowledgment rule must admit acknowledgment evidence")


#: 기한 오프셋의 바깥 한계 — 144일. `P3`(단계 전개)가 목표일에서 역산할 때 쓴다.
#: 🔒 **`recurrence` 가 있는 선언(P1)에는 여전히 ±1440(하루)이 강제된다** — `WorkPlan` 이
#: 그 좁은 규칙을 소유한다. 항목 하나만 보면 어느 패턴의 것인지 알 수 없기 때문이다.
MAX_DUE_OFFSET_MINUTES = 144 * 1_440


@dataclass(frozen=True)
class OperationItemDefinition:
    item_id: str
    label: str
    required_role: str
    due_offset_minutes: int
    severity_on_miss: Literal["info", "warning", "critical"]
    evidence_rule: OperationEvidenceRule
    privacy_class: Literal["public", "internal", "personal", "restricted"]
    # ── PLAN_61 Phase 2. 전부 기본값이 있다 ─────────────────────────────────
    # 🔒 기본값일 때는 canonical payload 에서 **빠진다**(`WorkPlan.canonical_payload`).
    #    안 그러면 기존 매장 행의 content_sha256 이 전부 바뀌고
    #    `operation_sessions.template_sha256` FK 가 끊긴다.
    depends_on: tuple[str, ...] = ()
    #: 판정 근거가 되는 기준 서술. 비면 그 항목은 M0 다 — 사람이 읽는 `label` 과 다르다.
    standard_text: str | None = None
    #: 업종 기본값에서 온 값인가. 화면이 '임시 기준' 이라고 말하는 근거(Q4).
    provisional: bool = False
    default_source: str | None = None

    def __post_init__(self) -> None:
        _text(self.item_id, "item_id", maximum=100)
        _text(self.label, "item label", maximum=300)
        _text(self.required_role, "required_role", maximum=100)
        if not -MAX_DUE_OFFSET_MINUTES <= self.due_offset_minutes <= MAX_DUE_OFFSET_MINUTES:
            raise InvalidValue("due offset is outside the admitted range")
        if self.item_id in self.depends_on:
            raise InvalidValue("item cannot depend on itself")
        if len(set(self.depends_on)) != len(self.depends_on):
            raise InvalidValue("item dependencies must be unique")
        if self.standard_text is not None:
            _text(self.standard_text, "standard_text", maximum=4_000)
        # 🔒 출처 없는 임시 기준은 "임시" 라고 말할 근거가 없다 — 그러면 그냥 우리가
        #    지어낸 숫자가 점주의 기준으로 굳는다.
        if self.provisional and not self.default_source:
            raise InvalidValue("provisional item must name its default_source")
        if self.default_source is not None:
            _text(self.default_source, "default_source", maximum=200)


@dataclass(frozen=True)
class OperationTemplate:
    template_id: str
    tenant_id: str
    store_id: str
    operation_kind: OperationKind
    version: int
    effective_from: datetime
    timezone: str
    calendar_rule: str
    items: tuple[OperationItemDefinition, ...]
    created_by: str

    def __post_init__(self) -> None:
        for value, field in (
            (self.template_id, "template_id"),
            (self.tenant_id, "tenant_id"),
            (self.store_id, "store_id"),
        ):
            _uuid(value, field)
        if self.version < 1:
            raise InvalidValue("template version must be positive")
        _aware(self.effective_from, "effective_from")
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise InvalidValue("template timezone is invalid") from exc
        _text(self.calendar_rule, "calendar_rule", maximum=1_000)
        _text(self.created_by, "created_by", maximum=200)
        if not self.items or len(self.items) > 100:
            raise InvalidValue("template must contain 1..100 items")
        item_ids = [item.item_id for item in self.items]
        if len(set(item_ids)) != len(item_ids):
            raise InvalidValue("template item ids must be unique")

    @property
    def content_sha256(self) -> str:
        canonical = {
            "calendar_rule": self.calendar_rule,
            "items": [
                {
                    "allowed_kinds": sorted(
                        kind.value for kind in item.evidence_rule.allowed_kinds
                    ),
                    "acknowledgment_required": item.evidence_rule.acknowledgment_required,
                    "due_offset_minutes": item.due_offset_minutes,
                    "item_id": item.item_id,
                    "label": item.label,
                    "minimum_count": item.evidence_rule.minimum_count,
                    "privacy_class": item.privacy_class,
                    "required_role": item.required_role,
                    "severity_on_miss": item.severity_on_miss,
                }
                for item in self.items
            ],
            "operation_kind": self.operation_kind.value,
            "store_id": self.store_id,
            "template_id": self.template_id,
            "timezone": self.timezone,
            "version": self.version,
        }
        return sha256(
            dumps(canonical, ensure_ascii=True, separators=(",", ":"), sort_keys=True).encode()
        ).hexdigest()


@dataclass(frozen=True)
class OperationEvidence:
    evidence_ref: str
    kind: EvidenceKind
    submitted_by: str
    observed_at: datetime
    received_at: datetime
    content_sha256: str

    def __post_init__(self) -> None:
        _ref(self.evidence_ref, "evidence_ref")
        _text(self.submitted_by, "submitted_by", maximum=200)
        _aware(self.observed_at, "observed_at")
        _aware(self.received_at, "received_at")
        if self.received_at < self.observed_at:
            raise InvalidValue("evidence receive time cannot precede observation")
        if len(self.content_sha256) != 64 or any(
            character not in "0123456789abcdef" for character in self.content_sha256
        ):
            raise InvalidValue("evidence content_sha256 must be a lowercase sha256 digest")


@dataclass(frozen=True)
class OperationItemResult:
    item_id: str
    assignee_id: str
    status: OperationItemStatus
    evidence: tuple[OperationEvidence, ...]
    deterministic_check_refs: tuple[str, ...]
    vision_judgment_ref: str | None
    vision_confidence: float | None
    override_ref: str | None
    submitted_at: datetime | None

    def __post_init__(self) -> None:
        _text(self.item_id, "item result item_id", maximum=100)
        _text(self.assignee_id, "item result assignee_id", maximum=200)
        if len({item.evidence_ref for item in self.evidence}) != len(self.evidence):
            raise InvalidValue("item evidence references must be unique")
        for reference in self.deterministic_check_refs:
            _ref(reference, "deterministic check reference")
        if self.vision_judgment_ref is not None:
            _ref(self.vision_judgment_ref, "vision_judgment_ref")
            if self.vision_confidence is None:
                raise InvalidValue("vision judgment requires confidence")
        if self.vision_confidence is not None and not 0 <= self.vision_confidence <= 1:
            raise InvalidValue("vision confidence must be between zero and one")
        if self.override_ref is not None:
            _ref(self.override_ref, "override_ref")
        if self.submitted_at is not None:
            _aware(self.submitted_at, "submitted_at")


@dataclass(frozen=True)
class OperationSession:
    session_id: str
    tenant_id: str
    store_id: str
    operation_kind: OperationKind
    business_date: date
    template_id: str
    template_version: int
    template_sha256: str
    template_items: tuple[OperationItemDefinition, ...]
    lifecycle: OperationSessionState
    opened_at: datetime | None
    due_at: datetime
    closed_at: datetime | None
    item_results: tuple[OperationItemResult, ...]
    version: int
    created_at: datetime
    updated_at: datetime
    predecessor_session_id: str | None = None

    @classmethod
    def schedule(
        cls,
        *,
        session_id: str,
        template: OperationTemplate | WorkPlan,
        business_date: date,
        due_at: datetime,
        now: datetime,
        assignments: tuple[tuple[str, str], ...],
        execution_store_id: str | None = None,
        predecessor_session_id: str | None = None,
    ) -> OperationSession:
        _uuid(session_id, "session_id")
        if predecessor_session_id is not None:
            _uuid(predecessor_session_id, "predecessor_session_id")
            if predecessor_session_id == session_id:
                raise InvalidValue("a session cannot replace itself")
        _aware(due_at, "due_at")
        _aware(now, "now")
        actual_store = template.store_id if execution_store_id is None else execution_store_id
        if actual_store is None:
            raise InvalidValue("a brand declaration requires an execution store")
        _uuid(actual_store, "execution_store_id")
        if template.store_id is not None and actual_store != template.store_id:
            raise InvalidValue("execution store must match a store-scoped declaration")
        try:
            operation_kind = OperationKind(template.operation_kind)
        except ValueError as exc:
            raise InvalidValue("F02 sessions support only open and close declarations") from exc
        expected_ids = {item.item_id for item in template.items}
        if {item_id for item_id, _ in assignments} != expected_ids:
            raise InvalidValue("assignments must cover every template item exactly once")
        if len(assignments) != len(expected_ids):
            raise InvalidValue("assignments contain duplicate items")
        results = tuple(
            OperationItemResult(
                item_id=item_id,
                assignee_id=assignee_id,
                status=OperationItemStatus.MISSING,
                evidence=(),
                deterministic_check_refs=(),
                vision_judgment_ref=None,
                vision_confidence=None,
                override_ref=None,
                submitted_at=None,
            )
            for item_id, assignee_id in assignments
        )
        return cls(
            session_id=session_id,
            tenant_id=template.tenant_id,
            store_id=actual_store,
            operation_kind=operation_kind,
            business_date=business_date,
            template_id=template.template_id,
            template_version=template.version,
            template_sha256=template.content_sha256,
            template_items=template.items,
            lifecycle=OperationSessionState.SCHEDULED,
            opened_at=None,
            due_at=due_at,
            closed_at=None,
            item_results=results,
            version=1,
            created_at=now,
            updated_at=now,
            predecessor_session_id=predecessor_session_id,
        )

    @property
    def dedupe_key(self) -> tuple[str, str, OperationKind, date, str, int, str | None]:
        return (
            self.tenant_id,
            self.store_id,
            self.operation_kind,
            self.business_date,
            self.template_id,
            self.template_version,
            self.predecessor_session_id,
        )

    @property
    def exception_item_ids(self) -> tuple[str, ...]:
        return tuple(
            item.item_id for item in self.item_results if item.status in EXCEPTION_ITEM_STATUSES
        )

    @property
    def external_effect_count(self) -> Literal[0]:
        return 0

    def _advance(self, now: datetime, **changes: Any) -> OperationSession:
        _aware(now, "now")
        if now < self.updated_at:
            raise InvalidValue("session time cannot move backwards")
        return replace(self, version=self.version + 1, updated_at=now, **changes)

    def open(self, *, now: datetime) -> OperationSession:
        if self.lifecycle is not OperationSessionState.SCHEDULED:
            raise IllegalTransition("only a scheduled session can open")
        return self._advance(now, lifecycle=OperationSessionState.OPEN, opened_at=now)

    def record_result(
        self,
        *,
        result: OperationItemResult,
        now: datetime,
        minimum_vision_confidence: float = 0.8,
        dependencies_satisfied: bool | None = None,
    ) -> OperationSession:
        if self.lifecycle not in {
            OperationSessionState.OPEN,
            OperationSessionState.COLLECTING,
            OperationSessionState.ASSESSING,
            OperationSessionState.EXCEPTION,
        }:
            raise IllegalTransition("session is not accepting item evidence")
        definitions = {item.item_id: item for item in self.template_items}
        definition = definitions.get(result.item_id)
        if definition is None:
            raise InvalidValue("result item is outside the frozen template")
        existing = {item.item_id: item for item in self.item_results}
        if result.assignee_id != existing[result.item_id].assignee_id:
            raise InvalidValue("result assignee differs from the frozen assignment")
        if result.status is OperationItemStatus.DONE and (
            definition.depends_on or dependencies_satisfied is False
        ):
            # The normal aggregate has every result. A staff RLS projection may
            # instead receive one authoritative, transaction-scoped boolean from
            # persistence; it must never manufacture another assignee's result.
            # Match close(): audited WAIVED is exceptional completion, not DONE.
            ready = dependencies_satisfied
            if ready is None:
                ready = all(
                    dependency in existing
                    and existing[dependency].status
                    in {OperationItemStatus.DONE, OperationItemStatus.WAIVED}
                    for dependency in definition.depends_on
                )
            if not ready:
                raise OperationDependenciesUnresolved("operation dependencies are unresolved")
        if any(item.kind not in definition.evidence_rule.allowed_kinds for item in result.evidence):
            raise InvalidValue("result contains an inadmissible evidence kind")
        if (
            len(result.evidence) < definition.evidence_rule.minimum_count
            and result.status is OperationItemStatus.DONE
        ):
            raise InvalidValue("insufficient evidence cannot satisfy an item")
        if definition.evidence_rule.acknowledgment_required and not any(
            item.kind is EvidenceKind.ACKNOWLEDGMENT for item in result.evidence
        ):
            if result.status is OperationItemStatus.DONE:
                raise InvalidValue("required acknowledgment is missing")
        if (
            result.status is OperationItemStatus.DONE
            and EvidenceKind.PHOTO in definition.evidence_rule.allowed_kinds
        ):
            if not any(item.kind is EvidenceKind.PHOTO for item in result.evidence):
                raise InvalidValue("photo evidence rule cannot be satisfied without a photo")
            if result.vision_judgment_ref is None or result.vision_confidence is None:
                raise InvalidValue("unavailable vision cannot complete a photo item")
            if result.vision_confidence < minimum_vision_confidence:
                raise InvalidValue("low-confidence vision cannot complete an item")
        if result.status is OperationItemStatus.WAIVED and result.override_ref is None:
            raise InvalidValue("waived item requires a manager override reference")
        next_results = tuple(
            result if item.item_id == result.item_id else item for item in self.item_results
        )
        exceptions = {
            OperationItemStatus.MISSING,
            OperationItemStatus.UNCERTAIN,
            OperationItemStatus.REJECTED,
        }
        lifecycle = (
            OperationSessionState.EXCEPTION
            if any(item.status in exceptions for item in next_results)
            else OperationSessionState.ASSESSING
        )
        return self._advance(now, lifecycle=lifecycle, item_results=next_results)

    def reassign(
        self, *, item_id: str, assignee_id: str, manager_audit_ref: str, now: datetime
    ) -> OperationSession:
        if self.lifecycle in {OperationSessionState.CLOSED, OperationSessionState.CANCELLED}:
            raise IllegalTransition("terminal session cannot be reassigned")
        _text(assignee_id, "assignee_id", maximum=200)
        _ref(manager_audit_ref, "manager_audit_ref")
        found = False
        results: list[OperationItemResult] = []
        for result in self.item_results:
            if result.item_id == item_id:
                found = True
                results.append(
                    replace(
                        result,
                        assignee_id=assignee_id,
                        status=OperationItemStatus.MISSING,
                        evidence=(),
                        deterministic_check_refs=(manager_audit_ref,),
                        vision_judgment_ref=None,
                        vision_confidence=None,
                        override_ref=None,
                        submitted_at=None,
                    )
                )
            else:
                results.append(result)
        if not found:
            raise InvalidValue("reassignment item is outside the frozen template")
        # Changing an assignee cannot start scheduled work; open owns that transition.
        next_lifecycle = (
            OperationSessionState.SCHEDULED
            if self.lifecycle is OperationSessionState.SCHEDULED
            else OperationSessionState.COLLECTING
        )
        return self._advance(now, lifecycle=next_lifecycle, item_results=tuple(results))

    def _require_complete_items(self) -> None:
        expected = {item.item_id for item in self.template_items}
        actual = {item.item_id for item in self.item_results}
        if not expected or expected != actual or len(actual) != len(self.item_results):
            raise IllegalTransition("complete frozen item coverage is required")
        if any(
            item.status not in {OperationItemStatus.DONE, OperationItemStatus.WAIVED}
            for item in self.item_results
        ):
            raise IllegalTransition("session completion contract is not satisfied")

    def assess_completion(self, *, now: datetime) -> OperationSession:
        """Assess complete collection using the full pinned aggregate.

        Staff evidence paths deliberately retain COLLECTING because their RLS
        projection cannot speak for other assignees. The authorized manager
        caller must supply the full frozen definition and actual result set.
        This is a real versioned transition, persisted before close.
        """
        if self.lifecycle is not OperationSessionState.COLLECTING:
            raise IllegalTransition("only collected work can enter completion assessment")
        self._require_complete_items()
        return self._advance(now, lifecycle=OperationSessionState.ASSESSING)

    def close(self, *, now: datetime) -> OperationSession:
        if self.lifecycle not in {
            OperationSessionState.ASSESSING,
            OperationSessionState.EXCEPTION,
        }:
            raise IllegalTransition("session is not ready for close assessment")
        self._require_complete_items()
        return self._advance(now, lifecycle=OperationSessionState.CLOSED, closed_at=now)

    def cancel(self, *, reason_ref: str, now: datetime) -> OperationSession:
        if self.lifecycle in {OperationSessionState.CLOSED, OperationSessionState.CANCELLED}:
            raise IllegalTransition("terminal session cannot be cancelled")
        _ref(reason_ref, "cancellation reason")
        return self._advance(now, lifecycle=OperationSessionState.CANCELLED)


__all__ = [
    "EvidenceKind",
    "OperationEvidence",
    "OperationEvidenceRule",
    "OperationItemDefinition",
    "OperationItemResult",
    "OperationItemStatus",
    "OperationKind",
    "OperationSession",
    "OperationSessionState",
    "OperationTemplate",
]
