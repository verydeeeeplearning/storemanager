"""Private, immutable review snapshots; acceptance belongs to canonical work links."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from enum import StrEnum
from hashlib import sha256
from typing import Any

from src.domain.entities.manager_case import CompletionContract
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_next_action import ManagerActionBasis, _authorization_digest
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    ManagerWorkScope,
    ResponsibilityPolicyBinding,
    _aware,
    _integer,
    _references,
    _uuid,
)
from src.domain.entities.redacted_summary import normalize_summary_body
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied
from src.domain.services.capability_catalog import require_capability


class ManagerIntentKind(StrEnum):
    QUESTION = "question"
    TASK = "task"
    RESPONSIBILITY = "responsibility"
    CHANGE = "change"
    STOP = "stop"


@dataclass(frozen=True, slots=True)
class ManagerIntentPayload:
    kind: ManagerIntentKind
    scope: ManagerWorkScope
    feature_id: str
    capability_ref: str
    objective_ref: str
    target_refs: tuple[str, ...]
    basis: tuple[ManagerActionBasis, ...]
    ambiguity_codes: tuple[str, ...]
    due_at: datetime | None
    policy: ResponsibilityPolicyBinding
    compiled_authorization_digest: str
    work_summary: str
    completion_contract: CompletionContract
    observation_scope_ref: str
    tool_arguments: dict[str, Any] | None = None
    schema_version: int = 2

    def __post_init__(self) -> None:
        if not isinstance(self.kind, ManagerIntentKind) or not isinstance(
            self.scope, ManagerWorkScope
        ):
            raise InvalidValue("intent needs typed kind and scope")
        if self.feature_id not in require_capability(self.capability_ref).feature_ids:
            raise InvalidValue("intent capability does not own its feature")
        if not isinstance(self.policy, ResponsibilityPolicyBinding):
            raise InvalidValue("intent needs an immutable policy binding")
        _authorization_digest(self.compiled_authorization_digest)
        self._validate_schema_version()
        if normalize_summary_body(self.work_summary) != self.work_summary:
            raise InvalidValue("operational goal must be normalized before review")
        if not isinstance(self.completion_contract, CompletionContract) or not (
            self.completion_contract.required_facts
            or self.completion_contract.required_internal_writes
            or self.completion_contract.required_external_receipts
            or self.completion_contract.human_attestation_required
        ):
            raise InvalidValue("accepted goal needs an explicit completion contract")
        expected_scope = f"manager-observation:{self.scope.store_id or '*'}:{self.feature_id}"
        if self.observation_scope_ref != expected_scope:
            raise InvalidValue("observation scope must bind the declared store and feature")
        if self.tool_arguments is not None:
            if not isinstance(self.tool_arguments, dict) or any(
                not isinstance(k, str) for k in self.tool_arguments
            ):
                raise InvalidValue("reviewed tool arguments must be a structured JSON object")
            try:
                encoded = json.dumps(
                    self.tool_arguments,
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                    ensure_ascii=False,
                )
            except (TypeError, ValueError) as exc:
                raise InvalidValue("reviewed tool arguments must be finite JSON values") from exc
            if len(encoded.encode()) > 16384:
                raise InvalidValue("reviewed tool arguments exceed bounded input size")
        if not isinstance(self.objective_ref, str) or not re.fullmatch(
            r"private-conversation:[0-9a-f-]{36}", self.objective_ref
        ):
            raise InvalidValue("intent objective must reference prepared private content")
        _uuid(self.objective_ref.removeprefix("private-conversation:"), "objective content")
        _references(self.target_refs, "intent target refs")
        for ref in self.target_refs:
            kind, _, identity = ref.partition(":")
            if kind not in {"store", "menu", "staff", "case"}:
                raise InvalidValue("intent targets need canonical typed identifiers")
            _uuid(identity, "intent target")
        if not isinstance(self.basis, tuple) or not self.basis or len(self.basis) > 100:
            raise InvalidValue("intent needs bounded immutable evidence basis")
        if any(not isinstance(value, ManagerActionBasis) for value in self.basis):
            raise InvalidValue("intent basis needs typed evidence metadata")
        if len({value.evidence_ref for value in self.basis}) != len(self.basis):
            raise InvalidValue("intent basis refs must be unique")
        _references(self.ambiguity_codes, "intent ambiguity codes")
        if any(not re.fullmatch(r"[a-z][a-z0-9_.]{0,63}", code) for code in self.ambiguity_codes):
            raise InvalidValue("intent ambiguity must use bounded codes")
        if self.due_at is not None:
            _aware(self.due_at, "intent due_at")

    def _validate_schema_version(self) -> None:
        if self.schema_version != 2 or type(self.schema_version) is not int:
            raise InvalidValue("intent payload schema requires fresh v2 review")


@dataclass(frozen=True, slots=True)
class ManagerIntentDraft:
    intent_id: str
    conversation_id: str
    source_message_id: str
    owner_actor_id: str
    item_index: int
    version: int
    source_claim_generation: int
    payload: ManagerIntentPayload
    created_at: datetime
    expires_at: datetime
    goal_id: str | None = None
    producer_run_id: str | None = None
    producer_run_version: int | None = None

    def __post_init__(self) -> None:
        for field in ("intent_id", "conversation_id", "source_message_id", "owner_actor_id"):
            _uuid(getattr(self, field), field)
        if not isinstance(self.payload, ManagerIntentPayload):
            raise InvalidValue("intent draft needs a typed payload")
        _integer(self.item_index, "item_index", 0)
        if self.item_index >= 20:
            raise InvalidValue("a message may contain at most twenty intent items")
        _integer(self.version, "draft version")
        _integer(self.source_claim_generation, "source claim generation")
        _aware(self.created_at, "draft created_at")
        _aware(self.expires_at, "draft expires_at")
        if self.expires_at <= self.created_at:
            raise InvalidValue("draft expiry must follow creation")
        if any(b.observed_at > self.created_at for b in self.payload.basis):
            raise InvalidValue("draft cannot cite future observations")
        if (self.producer_run_id is None) != (self.producer_run_version is None):
            raise InvalidValue("autonomous draft needs its bound run and version")
        if self.producer_run_id is not None:
            _uuid(self.producer_run_id, "producer run")
            assert self.producer_run_version is not None
            _integer(self.producer_run_version, "producer run version", 0)
        if self.goal_id is not None:
            _uuid(self.goal_id, "goal_id")
            if self.producer_run_id is None:
                raise InvalidValue("an autonomous goal needs its producer run")


def intent_json_metadata(value: Any) -> Any:
    """Canonical stored metadata conversion, never provider response parsing."""
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    if type(value) is date:
        return value.isoformat()
    if isinstance(value, frozenset):
        return sorted(value)
    raise TypeError("unsupported intent metadata value")


def intent_payload(draft: ManagerIntentDraft) -> dict:
    """Stored metadata serializer, never a model-output parser."""
    values = asdict(draft)
    # Old reviews bind exact serialized bytes. Absent agent provenance must not
    # change the v2/v3 review hash used by existing human acceptance receipts.
    for field in ("goal_id", "producer_run_id", "producer_run_version"):
        if values[field] is None:
            del values[field]
    return json.loads(json.dumps(values, default=intent_json_metadata))


def intent_preview_hash(draft: ManagerIntentDraft) -> str:
    return sha256(
        json.dumps(intent_payload(draft), sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _require_private_review_access(
    draft: ManagerIntentDraft, access: ConversationAccess, now: datetime, *, require_store: bool
) -> None:
    _aware(now, "review now")
    scope = draft.payload.scope
    if (
        scope.tenant_id != access.tenant_id
        or draft.owner_actor_id != access.actor_id
        or now >= draft.expires_at
        or access.role not in {"owner", "hq_admin", "store_manager"}
        or (
            (require_store or scope.store_id is not None)
            and scope.store_id not in access.authorized_store_ids
        )
    ):
        raise PermissionDenied("private intent is not accessible")


def validate_intent_dismissal(
    draft: ManagerIntentDraft,
    *,
    access: ConversationAccess,
    expected_version: int,
    preview_hash: str,
    now: datetime,
) -> None:
    """Non-acceptance only narrows, so questions, ambiguity and stale basis stay dismissible."""
    _require_private_review_access(draft, access, now, require_store=False)
    if expected_version != draft.version or preview_hash != intent_preview_hash(draft):
        raise ManagerContractConflict("intent dismissal version/hash is stale")


def validate_intent_review(
    draft: ManagerIntentDraft,
    *,
    access: ConversationAccess,
    expected_version: int,
    preview_hash: str,
    resolved_target_refs: tuple[str, ...],
    now: datetime,
) -> None:
    _require_private_review_access(draft, access, now, require_store=True)
    if draft.payload.kind is ManagerIntentKind.QUESTION:
        raise IllegalTransition("a question cannot be accepted as work")
    if (
        expected_version != draft.version
        or preview_hash != intent_preview_hash(draft)
        or resolved_target_refs != draft.payload.target_refs
        or draft.payload.ambiguity_codes
    ):
        raise ManagerContractConflict("intent review version/hash/targets are unresolved or stale")
    if any(now >= basis.stale_after for basis in draft.payload.basis):
        raise ManagerContractConflict("intent review basis requires reassessment")
    # Canonical current target versions, policy, completion and actual work creation
    # must still be verified by the confirmation transaction. This guard grants nothing.
