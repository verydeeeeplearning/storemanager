"""K09 immutable contact review and enrichment of existing approval stager fields.

No approval, run, principal, outbox or dispatch authority is created here. Current
snapshots must come from trusted readers within the effect owner's transaction.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from src.domain.entities.manager_next_action import (
    ManagerActionAdmission,
    ManagerNextAction,
    NextActionKind,
    NextActionSubjectKind,
    validate_manager_next_action_selection,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import CrossTenantAccess, InvalidValue, PermissionDenied
from src.domain.value_objects.approval import canonical_payload_hash


def _canonical_uuid(value: object) -> None:
    if not isinstance(value, str):
        raise InvalidValue("manager contact requires canonical UUID strings")
    try:
        canonical = str(UUID(value))
    except ValueError as exc:
        raise InvalidValue("manager contact requires canonical UUID strings") from exc
    if canonical != value:
        raise InvalidValue("manager contact requires canonical UUID strings")


def _integer(value: int, minimum: int = 1) -> None:
    if type(value) is not int or value < minimum:
        raise InvalidValue("manager contact integer is out of range")


def _utc(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue("manager contact requires timezone-aware dates")
    return value.astimezone(UTC)


class ContactPurpose(StrEnum):
    TRANSACTIONAL_INFORMATION = "transactional_information"
    ADVERTISEMENT = "advertisement"


class ContactChannel(StrEnum):
    APP = "app"


class ContactSenderKind(StrEnum):
    HUMAN = "human"
    SERVICE = "service"


@dataclass(frozen=True, slots=True)
class ContactSender:
    """Reviewed sender reference; not a requester, credential or approval actor."""

    kind: ContactSenderKind
    principal_id: str

    def __post_init__(self) -> None:
        if not isinstance(self.kind, ContactSenderKind):
            raise InvalidValue("manager contact sender kind must be explicit")
        _canonical_uuid(self.principal_id)

    def to_payload(self) -> dict[str, str]:
        return {"kind": self.kind.value, "principal_id": self.principal_id}


@dataclass(frozen=True, slots=True)
class ContactScope:
    """Per-recipient counts of the exact message within [start, end), not retries."""

    purpose: ContactPurpose
    recipient_ids: tuple[str, ...]
    channel: ContactChannel
    message: str = field(repr=False)
    window_start: datetime
    window_end: datetime
    initial_count: int
    followup_count: int
    sender: ContactSender
    followup_at: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.purpose, ContactPurpose) or not isinstance(
            self.channel, ContactChannel
        ):
            raise InvalidValue("manager contact purpose and supported channel must be explicit")
        if not isinstance(self.sender, ContactSender):
            raise InvalidValue("manager contact requires a typed sender reference")
        if not isinstance(self.recipient_ids, tuple) or not self.recipient_ids:
            raise InvalidValue("manager contact requires an immutable exact recipient set")
        for recipient in self.recipient_ids:
            _canonical_uuid(recipient)
        if len(set(self.recipient_ids)) != len(self.recipient_ids):
            raise InvalidValue("manager contact recipients must be unique")
        object.__setattr__(self, "recipient_ids", tuple(sorted(self.recipient_ids)))
        if not isinstance(self.message, str) or not self.message.strip():
            raise InvalidValue("manager contact requires the exact nonempty message")
        _integer(self.initial_count)
        _integer(self.followup_count, 0)
        object.__setattr__(self, "window_start", _utc(self.window_start))
        object.__setattr__(self, "window_end", _utc(self.window_end))
        if self.window_end <= self.window_start:
            raise InvalidValue("manager contact window must have positive duration")
        if self.followup_at is not None:
            object.__setattr__(self, "followup_at", _utc(self.followup_at))
            if (
                self.followup_count != 1
                or not self.window_start < self.followup_at < self.window_end
            ):
                raise InvalidValue(
                    "an exact followup instant requires reviewed count1 and a live window"
                )

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "purpose": self.purpose.value,
            "recipient_ids": list(self.recipient_ids),
            "channel": self.channel.value,
            "message": self.message,
            "window_start": self.window_start.isoformat(),
            "window_end": self.window_end.isoformat(),
            "initial_count": self.initial_count,
            "followup_count": self.followup_count,
            "sender": self.sender.to_payload(),
        }
        if self.followup_at is not None:
            payload["followup_at"] = self.followup_at.isoformat()
        return payload


@dataclass(frozen=True, slots=True)
class SelectedContactDecision:
    """A server-read selected decision plus its head and lifecycle admission.

    Construction validates shape; it does not establish current DB authority.
    Case stop invalidation remains its current version; Case epoch stays zero.
    """

    decision: ManagerNextAction = field(repr=False)
    head_version: int
    admission: ManagerActionAdmission

    def __post_init__(self) -> None:
        if not isinstance(self.decision, ManagerNextAction):
            raise InvalidValue("manager contact requires the typed selected decision")
        if not isinstance(self.admission, ManagerActionAdmission):
            raise InvalidValue("manager contact requires server-derived lifecycle admission")
        _integer(self.head_version)
        action = self.decision
        if action.subject_kind is not NextActionSubjectKind.CASE or action.stop_epoch != 0:
            raise PermissionDenied(
                "manager contact supports the existing Case version boundary only"
            )
        if action.capability_ref != "mgr01" or action.action_kind not in {
            NextActionKind.PROPOSE_ACTION,
            NextActionKind.REQUEST_MISSING_INPUT,
        }:
            raise PermissionDenied("only a manager contact proposal can be reviewed here")
        for identifier in (
            action.scope.tenant_id,
            action.scope.store_id,
            action.subject_id,
            action.decision_id,
            action.producer_run_id,
        ):
            _canonical_uuid(identifier)
        for identifier in (action.supersedes_decision_id, action.producer_handoff_ref):
            if identifier is not None:
                _canonical_uuid(identifier)
        normalized = replace(
            action,
            created_at=_utc(action.created_at),
            basis=tuple(
                sorted(
                    (
                        replace(
                            item,
                            observed_at=_utc(item.observed_at),
                            stale_after=_utc(item.stale_after),
                        )
                        for item in action.basis
                    ),
                    key=lambda item: item.evidence_ref,
                )
            ),
        )
        object.__setattr__(self, "decision", normalized)

    def to_payload(self) -> dict[str, Any]:
        # Preserve the actual decision, including producer and runtime/tool pins.
        action = asdict(self.decision)
        action["subject_kind"] = self.decision.subject_kind.value
        action["action_kind"] = self.decision.action_kind.value
        action["created_at"] = self.decision.created_at.isoformat()
        action["basis"] = [
            {
                "evidence_ref": item.evidence_ref,
                "version": item.version,
                "observed_at": item.observed_at.isoformat(),
                "stale_after": item.stale_after.isoformat(),
            }
            for item in self.decision.basis
        ]
        action["missing_inputs"] = list(self.decision.missing_inputs)
        return {
            "head_version": self.head_version,
            "admission": self.admission.value,
            "decision": action,
        }


def _validate_selected(selected: SelectedContactDecision, at: datetime) -> None:
    action = selected.decision
    validate_manager_next_action_selection(
        action=action,
        scope=action.scope,
        subject_kind=action.subject_kind,
        subject_id=action.subject_id,
        subject_version=action.subject_version,
        stop_epoch=action.stop_epoch,
        policy=action.policy,
        compiled_authorization_digest=action.compiled_authorization_digest,
        toolset_digest=action.toolset_digest,
        runtime_artifact_ref=action.runtime_artifact_ref,
        executable_digest=action.executable_digest,
        model_ref=action.model_ref,
        prompt_ref=action.prompt_ref,
        allowed_tool_names=frozenset(),
        current_basis=action.basis,
        admission=selected.admission,
        at=at,
        for_dispatch=True,
    )


@dataclass(frozen=True, slots=True)
class ManagerContactPreview:
    selected: SelectedContactDecision
    contact: ContactScope
    prepared_at: datetime
    review_expires_at: datetime

    def __post_init__(self) -> None:
        if not isinstance(self.selected, SelectedContactDecision) or not isinstance(
            self.contact, ContactScope
        ):
            raise InvalidValue("manager contact preview requires typed immutable inputs")
        object.__setattr__(self, "prepared_at", _utc(self.prepared_at))
        object.__setattr__(self, "review_expires_at", _utc(self.review_expires_at))
        if not self.prepared_at < self.review_expires_at <= self.contact.window_end:
            raise InvalidValue("manager contact review needs an explicit bounded expiry")
        _validate_selected(self.selected, self.prepared_at)

    def to_payload(self) -> dict[str, Any]:
        return {
            "schema_version": 2 if self.contact.followup_at is not None else 1,
            "contact": self.contact.to_payload(),
            "selected_manager": self.selected.to_payload(),
            "prepared_at": self.prepared_at.isoformat(),
            "review_expires_at": self.review_expires_at.isoformat(),
        }

    @property
    def private_snapshot_hash(self) -> str:
        """Private frozen source snapshot; never serialize this snapshot to approvals."""
        return canonical_payload_hash(self.to_payload())


def validate_manager_contact_review(
    preview: ManagerContactPreview,
    *,
    current_selected: SelectedContactDecision,
    current_contact: ContactScope,
    at: datetime,
) -> None:
    """Compare trusted current snapshots; not a substitute for same-Tx DB guards."""
    if (
        not isinstance(preview, ManagerContactPreview)
        or not isinstance(current_selected, SelectedContactDecision)
        or not isinstance(current_contact, ContactScope)
    ):
        raise InvalidValue("manager contact review requires typed current snapshots")
    checked_at = _utc(at)
    if current_selected.decision.scope.tenant_id != preview.selected.decision.scope.tenant_id:
        raise CrossTenantAccess("manager contact current tenant changed")
    _validate_selected(current_selected, checked_at)
    if current_selected != preview.selected or current_contact != preview.contact:
        raise ManagerContractConflict("manager contact semantic scope or selected decision changed")
    if checked_at < preview.prepared_at:
        raise InvalidValue("manager contact cannot be reviewed before preparation")
    if checked_at >= preview.review_expires_at:
        raise ManagerContractConflict("manager contact review expired")


def _digest(value: object) -> None:
    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise InvalidValue("manager contact requires a lowercase SHA-256 digest")


@dataclass(frozen=True, slots=True)
class ContactDecisionBinding:
    """Public identifiers and opaque digests, not private source metadata or grants.

    canonical_decision_hash hashes the normalized decoded domain decision via
    canonical_payload_hash. The private repository must separately verify its
    own stored decision_digest before projecting that decision here.
    """

    tenant_id: str
    store_id: str
    decision_id: str
    decision_version: int
    head_version: int
    subject_id: str
    subject_version: int
    stop_epoch: int
    policy_version: int
    policy_hash: str
    basis_hash: str
    canonical_decision_hash: str

    def __post_init__(self) -> None:
        for value in (self.tenant_id, self.store_id, self.decision_id, self.subject_id):
            _canonical_uuid(value)
        for version in (
            self.decision_version,
            self.head_version,
            self.subject_version,
            self.policy_version,
        ):
            _integer(version)
        if type(self.stop_epoch) is not int or self.stop_epoch != 0:
            raise InvalidValue("manager contact binding supports Case version invalidation only")
        for value in (self.policy_hash, self.basis_hash, self.canonical_decision_hash):
            _digest(value)

    def to_payload(self) -> dict[str, Any]:
        return {**asdict(self), "subject_kind": "case"}


@dataclass(frozen=True, slots=True)
class ManagerContactApprovalPreview:
    """Operational approval storage, containing no private ManagerNextAction snapshot."""

    contact: ContactScope
    manager_binding: ContactDecisionBinding
    prepared_at: datetime
    review_expires_at: datetime
    private_snapshot_hash: str

    def __post_init__(self) -> None:
        if not isinstance(self.contact, ContactScope) or not isinstance(
            self.manager_binding, ContactDecisionBinding
        ):
            raise InvalidValue("manager contact approval requires typed public scope and binding")
        _digest(self.private_snapshot_hash)
        object.__setattr__(self, "prepared_at", _utc(self.prepared_at))
        object.__setattr__(self, "review_expires_at", _utc(self.review_expires_at))
        if not self.prepared_at < self.review_expires_at <= self.contact.window_end:
            raise InvalidValue("manager contact approval requires a bounded review window")

    @property
    def tenant_id(self) -> str:
        return self.manager_binding.tenant_id

    @property
    def store_id(self) -> str:
        return self.manager_binding.store_id

    @classmethod
    def from_private(cls, value: ManagerContactPreview) -> ManagerContactApprovalPreview:
        selected = value.selected
        action = selected.decision
        canonical = selected.to_payload()["decision"]
        return cls(
            value.contact,
            ContactDecisionBinding(
                action.scope.tenant_id,
                str(action.scope.store_id),
                action.decision_id,
                action.decision_version,
                selected.head_version,
                action.subject_id,
                action.subject_version,
                action.stop_epoch,
                action.policy.version,
                canonical_payload_hash(canonical["policy"]),
                canonical_payload_hash({"basis": canonical["basis"]}),
                canonical_payload_hash(canonical),
            ),
            value.prepared_at,
            value.review_expires_at,
            value.private_snapshot_hash,
        )

    def to_payload(self) -> dict[str, Any]:
        return {
            "schema_version": 2 if self.contact.followup_at is not None else 1,
            "contact": self.contact.to_payload(),
            "manager_binding": self.manager_binding.to_payload(),
            "prepared_at": self.prepared_at.isoformat(),
            "review_expires_at": self.review_expires_at.isoformat(),
            "private_snapshot_hash": self.private_snapshot_hash,
        }

    @property
    def semantic_hash(self) -> str:
        return canonical_payload_hash(self.to_payload())

    @property
    def action_preview(self) -> str:
        contact, binding = self.contact, self.manager_binding
        purpose = (
            "거래 안내" if contact.purpose is ContactPurpose.TRANSACTIONAL_INFORMATION else "광고"
        )
        return (
            f"{purpose} · 앱 연락 · 수신자 {', '.join(contact.recipient_ids)}\n"
            f"기간 {contact.window_start.isoformat()} ~ {contact.window_end.isoformat()}\n"
            f"수신자별 최초 {contact.initial_count}회 · 후속 {contact.followup_count}회\n"
            + (
                f"후속 문의 시각 {contact.followup_at.isoformat()}\n"
                if contact.followup_at is not None
                else ""
            )
            + f"발신 주체 {contact.sender.kind.value}:{contact.sender.principal_id}\n"
            f"Case {binding.subject_id} v{binding.subject_version} · "
            f"판단 {binding.decision_id} v{binding.decision_version} · "
            f"head v{binding.head_version}\n{contact.message}"
        )


def parse_manager_contact_approval_payload(
    payload: object, semantic_hash: object
) -> ManagerContactApprovalPreview:
    """Decode persisted public JSON, requiring the exact canonical public schema."""
    _digest(semantic_hash)
    try:
        if (
            not isinstance(payload, dict)
            or type(payload.get("schema_version")) is not int
            or payload["schema_version"] not in {1, 2}
        ):
            raise InvalidValue("manager contact approval schema is invalid")
        raw = payload["contact"]
        if not isinstance(raw, dict) or not isinstance(raw["recipient_ids"], list):
            raise InvalidValue("manager contact approval contact shape is invalid")
        sender = raw["sender"]
        contact = ContactScope(
            ContactPurpose(raw["purpose"]),
            tuple(raw["recipient_ids"]),
            ContactChannel(raw["channel"]),
            raw["message"],
            datetime.fromisoformat(raw["window_start"]),
            datetime.fromisoformat(raw["window_end"]),
            raw["initial_count"],
            raw["followup_count"],
            ContactSender(ContactSenderKind(sender["kind"]), sender["principal_id"]),
            None if raw.get("followup_at") is None else datetime.fromisoformat(raw["followup_at"]),
        )
        binding = dict(payload["manager_binding"])
        if binding.pop("subject_kind") != "case":
            raise InvalidValue("manager contact approval subject is unsupported")
        value = ManagerContactApprovalPreview(
            contact,
            ContactDecisionBinding(**binding),
            datetime.fromisoformat(payload["prepared_at"]),
            datetime.fromisoformat(payload["review_expires_at"]),
            payload["private_snapshot_hash"],
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidValue("manager contact approval payload is invalid") from exc
    if value.to_payload() != payload:
        raise InvalidValue(
            "manager contact approval payload must be canonical and contain only public fields"
        )
    if value.semantic_hash != semantic_hash:
        raise ManagerContractConflict("manager contact approval public semantic hash changed")
    return value


def validate_manager_contact_approval_source(
    preview: ManagerContactApprovalPreview,
    *,
    current_selected: SelectedContactDecision,
    current_contact: ContactScope,
    at: datetime,
) -> None:
    """Reconstruct both hashes from trusted same-Tx private source, never grant by a client hash."""
    if not isinstance(preview, ManagerContactApprovalPreview):
        raise InvalidValue("manager contact source validation requires a typed public preview")
    private = ManagerContactPreview(
        current_selected, current_contact, preview.prepared_at, preview.review_expires_at
    )
    validate_manager_contact_review(
        private, current_selected=current_selected, current_contact=current_contact, at=at
    )
    if ManagerContactApprovalPreview.from_private(private) != preview:
        raise ManagerContractConflict(
            "manager contact approval no longer matches its canonical private source"
        )


@dataclass(frozen=True, slots=True)
class ManagerContactStagerPreview:
    """Existing stager enrichment; deliberately no requester or effect payload."""

    preview: ManagerContactPreview
    max_action_preview_chars: int

    def __post_init__(self) -> None:
        if not isinstance(self.preview, ManagerContactPreview):
            raise InvalidValue("manager contact stager preview requires typed input")
        _integer(self.max_action_preview_chars)
        if len(self.public_preview.action_preview) > self.max_action_preview_chars:
            raise InvalidValue("manager contact action preview exceeds the stager's explicit bound")

    @property
    def action_preview(self) -> str:
        return self.public_preview.action_preview

    @property
    def public_preview(self) -> ManagerContactApprovalPreview:
        return ManagerContactApprovalPreview.from_private(self.preview)

    @property
    def preview_json(self) -> str:
        return json.dumps(
            self.public_preview.to_payload(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )

    def stager_fields(self) -> dict[str, Any]:
        return {
            "preview_ref": (
                f"manager-contact:v{self.public_preview.to_payload()['schema_version']}:"
                f"sha256:{self.public_preview.semantic_hash}"
            ),
            "action_preview": self.action_preview,
            "store_id": str(self.preview.selected.decision.scope.store_id),
            "execute_before": self.preview.review_expires_at.isoformat(),
            "manager_contact_preview": self.public_preview.to_payload(),
            "manager_contact_semantic_hash": self.public_preview.semantic_hash,
        }


def prepare_manager_contact_stager_preview(
    *,
    preview: ManagerContactPreview,
    current_selected: SelectedContactDecision,
    current_contact: ContactScope,
    at: datetime,
    max_action_preview_chars: int,
) -> ManagerContactStagerPreview:
    validate_manager_contact_review(
        preview, current_selected=current_selected, current_contact=current_contact, at=at
    )
    return ManagerContactStagerPreview(preview, max_action_preview_chars)
