"""Human selection of immutable v1 candidates, separate from execution approval."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime
from enum import StrEnum
from hashlib import sha256

from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.entities.manager_intent import (
    ManagerIntentDraft,
    ManagerIntentKind,
    intent_json_metadata,
    intent_preview_hash,
)
from src.domain.entities.manager_responsibility import (
    ManagerContractConflict,
    _aware,
    _integer,
    _uuid,
)
from src.domain.entities.redacted_summary import MAX_SUMMARY_BYTES, normalize_summary_body
from src.domain.errors import IllegalTransition, InvalidValue, PermissionDenied


def _digest(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value):
        raise InvalidValue("family witness requires a SHA-256 digest")


class IntentFamilyState(StrEnum):
    OPEN = "open"
    ACCEPTED = "accepted"
    DISMISSED = "dismissed"


@dataclass(frozen=True, slots=True)
class ManagerIntentSourceWitness:
    message_id: str
    body_ref: str
    content_sha256: str
    sequence: int
    expires_at: datetime

    def __post_init__(self) -> None:
        _uuid(self.message_id, "source message")
        if not isinstance(self.body_ref, str) or not self.body_ref.startswith(
            "private-conversation:"
        ):
            raise InvalidValue("source witness needs prepared private content")
        _uuid(self.body_ref.removeprefix("private-conversation:"), "source content")
        _digest(self.content_sha256)
        _integer(self.sequence, "source sequence")
        _aware(self.expires_at, "source expiry")


@dataclass(frozen=True, slots=True)
class ManagerIntentFamily:
    family_id: str
    tenant_id: str
    owner_actor_id: str
    conversation_id: str
    store_ids: tuple[str, ...]
    original: ManagerIntentDraft
    original_source: ManagerIntentSourceWitness
    logical_version: int
    head_intent_id: str
    head_preview_hash: str
    created_at: datetime
    expires_at: datetime
    state: IntentFamilyState = IntentFamilyState.OPEN

    def __post_init__(self) -> None:
        for field in (
            "family_id",
            "tenant_id",
            "owner_actor_id",
            "conversation_id",
            "head_intent_id",
        ):
            _uuid(getattr(self, field), field)
        _integer(self.logical_version, "logical version")
        _digest(self.head_preview_hash)
        _aware(self.created_at, "family creation")
        _aware(self.expires_at, "family expiry")
        if not isinstance(self.state, IntentFamilyState):
            raise InvalidValue("family requires a typed terminal state")
        if (
            not isinstance(self.store_ids, tuple)
            or not self.store_ids
            or len(set(self.store_ids)) != len(self.store_ids)
        ):
            raise InvalidValue("family needs immutable full conversation store scope")
        for store in self.store_ids:
            _uuid(store, "family store")
        original = self.original
        if (
            original.version != 1
            or original.payload.kind is not ManagerIntentKind.TASK
            or original.payload.ambiguity_codes
            or original.owner_actor_id != self.owner_actor_id
            or original.conversation_id != self.conversation_id
            or original.payload.scope.tenant_id != self.tenant_id
            or original.payload.scope.store_id not in self.store_ids
            or self.original_source.message_id != original.source_message_id
            or self.original_source.body_ref != original.payload.objective_ref
            or self.expires_at <= self.created_at
            or self.expires_at > min(original.expires_at, self.original_source.expires_at)
        ):
            raise InvalidValue(
                "family must preserve its original private TASK/source scope and deadline"
            )
        if self.logical_version == 1 and (
            self.head_intent_id != original.intent_id
            or self.head_preview_hash != intent_preview_hash(original)
        ):
            raise InvalidValue("initial family head must be the original immutable v1")


@dataclass(frozen=True, slots=True)
class ManagerIntentFamilyAdoption:
    family_id: str
    expected_logical_version: int
    expected_head_intent_id: str
    expected_head_preview_hash: str
    family_preview_hash: str
    candidate_intent_id: str
    candidate_preview_hash: str

    def __post_init__(self) -> None:
        for field in ("family_id", "expected_head_intent_id", "candidate_intent_id"):
            _uuid(getattr(self, field), field)
        _integer(self.expected_logical_version, "expected logical version")
        for field in (
            "expected_head_preview_hash",
            "family_preview_hash",
            "candidate_preview_hash",
        ):
            _digest(getattr(self, field))


@dataclass(frozen=True, slots=True)
class ManagerIntentCorrectionRequest:
    """Bounded canonical preparation; dates/targets are explicit human selections.

    `objective` is a complete replacement goal, not a pronoun/partial-message
    reconstruction contract. No model output may manufacture this human command.
    """

    original_intent_id: str
    expected_logical_version: int
    expected_head_intent_id: str
    expected_head_preview_hash: str
    expected_conversation_version: int
    client_message_id: str
    store_id: str
    business_date: date
    target_refs: tuple[str, ...]
    objective: str

    def __post_init__(self) -> None:
        for field in (
            "original_intent_id",
            "expected_head_intent_id",
            "client_message_id",
            "store_id",
        ):
            _uuid(getattr(self, field), field)
        _integer(self.expected_logical_version, "expected logical version")
        _integer(self.expected_conversation_version, "expected conversation version")
        _digest(self.expected_head_preview_hash)
        if type(self.business_date) is not date:
            raise InvalidValue("correction requires a selected calendar date")
        if (
            not isinstance(self.target_refs, tuple)
            or not self.target_refs
            or len(self.target_refs) > 20
        ):
            raise InvalidValue("correction requires bounded explicit targets")
        for ref in self.target_refs:
            if not isinstance(ref, str) or ref.partition(":")[0] not in {
                "store",
                "menu",
                "staff",
                "case",
            }:
                raise InvalidValue("correction target must be canonical")
            _uuid(ref.partition(":")[2], "correction target")
        if (
            not isinstance(self.objective, str)
            or not self.objective.strip()
            or len(self.objective.encode()) > MAX_SUMMARY_BYTES
            or normalize_summary_body(self.objective) != self.objective
        ):
            raise InvalidValue("correction needs a bounded normalized complete goal")
        canonical_correction_body(self)


def correction_request_hash(request: ManagerIntentCorrectionRequest) -> str:
    return sha256(
        json.dumps(
            asdict(request), sort_keys=True, separators=(",", ":"), default=intent_json_metadata
        ).encode()
    ).hexdigest()


def canonical_correction_body(request: ManagerIntentCorrectionRequest) -> str:
    """Private intake only; scope is checked against stored family before append."""
    return normalize_summary_body(
        f"매장 {request.store_id}\n영업일 {request.business_date.isoformat()}\n"
        f"대상 {', '.join(request.target_refs)}\n완료할 업무: {request.objective}"
    )


@dataclass(frozen=True, slots=True)
class ManagerIntentCorrectionReceipt:
    family: ManagerIntentFamily
    reservation_id: str
    source: ManagerIntentSourceWitness
    conversation_version: int


@dataclass(frozen=True, slots=True)
class ManagerIntentFamilyAdoptionReceipt:
    adoption_id: str
    family_id: str
    logical_version: int
    candidate_intent_id: str
    candidate_preview_hash: str
    request_hash: str
    adopted_at: datetime


def family_preview_hash(family: ManagerIntentFamily) -> str:
    """Selection envelope; never replaces the actual candidate's preview hash."""
    envelope = {
        "family_id": family.family_id,
        "tenant_id": family.tenant_id,
        "owner_actor_id": family.owner_actor_id,
        "conversation_id": family.conversation_id,
        "store_ids": sorted(family.store_ids),
        "original_intent_id": family.original.intent_id,
        "original_preview_hash": intent_preview_hash(family.original),
        "original_source": asdict(family.original_source),
        "logical_version": family.logical_version,
        "head_intent_id": family.head_intent_id,
        "head_preview_hash": family.head_preview_hash,
        "expires_at": family.expires_at,
        "state": family.state,
    }
    return sha256(
        json.dumps(
            envelope, sort_keys=True, separators=(",", ":"), default=intent_json_metadata
        ).encode()
    ).hexdigest()


def require_family_access(
    family: ManagerIntentFamily, access: ConversationAccess, now: datetime
) -> None:
    _aware(now, "family now")
    if (
        family.tenant_id != access.tenant_id
        or family.owner_actor_id != access.actor_id
        or access.role not in {"owner", "hq_admin", "store_manager"}
        or not set(family.store_ids).issubset(access.authorized_store_ids)
        or now >= min(family.expires_at, family.original_source.expires_at)
    ):
        raise PermissionDenied("private intent family is not accessible")


def require_family_head(family: ManagerIntentFamily, intent_id: str, preview_hash: str) -> None:
    if family.state is not IntentFamilyState.OPEN:
        raise IllegalTransition("terminal intent family cannot reopen")
    if intent_id != family.head_intent_id or preview_hash != family.head_preview_hash:
        raise ManagerContractConflict("intent is not the selected family head")


def require_family_reservation(
    family: ManagerIntentFamily,
    *,
    expected_logical_version: int,
    expected_head_intent_id: str,
    expected_head_preview_hash: str,
    expected_family_preview_hash: str,
) -> None:
    """An older preparation needs a new candidate, not just a refreshed CAS."""
    require_family_head(family, expected_head_intent_id, expected_head_preview_hash)
    if (
        family.logical_version != expected_logical_version
        or family_preview_hash(family) != expected_family_preview_hash
    ):
        raise ManagerContractConflict("correction preparation was based on an older family head")


def require_family_candidate(
    family: ManagerIntentFamily,
    candidate: ManagerIntentDraft,
    source: ManagerIntentSourceWitness,
    access: ConversationAccess,
    *,
    now: datetime,
) -> None:
    require_family_access(family, access, now)
    if family.state is not IntentFamilyState.OPEN:
        raise IllegalTransition("terminal intent family cannot prepare or adopt candidates")
    if now >= min(candidate.expires_at, source.expires_at):
        raise PermissionDenied("correction source or candidate is expired")
    original, payload = family.original, candidate.payload
    if (
        candidate.version != 1
        or candidate.item_index != 0
        or candidate.intent_id == original.intent_id
        or candidate.owner_actor_id != family.owner_actor_id
        or candidate.conversation_id != family.conversation_id
        or candidate.source_message_id == original.source_message_id
        or candidate.source_message_id != source.message_id
        or payload.objective_ref != source.body_ref
        or source.sequence <= family.original_source.sequence
        or candidate.created_at > now
        or payload.kind is not ManagerIntentKind.TASK
        or payload.ambiguity_codes
        or payload.scope != original.payload.scope
        or payload.feature_id != original.payload.feature_id
        or payload.capability_ref != original.payload.capability_ref
        or payload.target_refs != original.payload.target_refs
        or payload.policy != original.payload.policy
        or payload.compiled_authorization_digest != original.payload.compiled_authorization_digest
    ):
        raise ManagerContractConflict(
            "correction must be one new exact v1 TASK within original authority"
        )


def adopt_intent_candidate(
    *,
    family: ManagerIntentFamily,
    candidate: ManagerIntentDraft,
    source: ManagerIntentSourceWitness,
    access: ConversationAccess,
    request: ManagerIntentFamilyAdoption,
    now: datetime,
) -> ManagerIntentFamily:
    require_family_candidate(family, candidate, source, access, now=now)
    if (
        request.family_id != family.family_id
        or request.expected_logical_version != family.logical_version
        or request.expected_head_intent_id != family.head_intent_id
        or request.expected_head_preview_hash != family.head_preview_hash
        or request.family_preview_hash != family_preview_hash(family)
        or request.candidate_intent_id != candidate.intent_id
        or request.candidate_preview_hash != intent_preview_hash(candidate)
        or candidate.intent_id == family.head_intent_id
    ):
        raise ManagerContractConflict("family selection or candidate preview changed")
    return replace(
        family,
        logical_version=family.logical_version + 1,
        head_intent_id=candidate.intent_id,
        head_preview_hash=intent_preview_hash(candidate),
        expires_at=min(family.expires_at, candidate.expires_at, source.expires_at),
    )
