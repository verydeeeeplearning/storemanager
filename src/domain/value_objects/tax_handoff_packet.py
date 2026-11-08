"""F027의 불변 자료 묶음과 승인·점주 전달 기록 계약.

원본 읽기와 현재 권한 확인은 포트가 담당합니다. 점주 전달 기록은 공급자 영수증이나
수신자 확인, 전문가 검토를 대신하지 않습니다.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import date, datetime
from hashlib import sha256
from typing import Literal

from src.domain.errors import IllegalTransition, InvalidValue
from src.domain.services.governance import validate_digest
from src.domain.services.korea_time import kst_date
from src.domain.services.tax_handoff import validate_period
from src.domain.value_objects.approval import canonical_payload_hash
from src.domain.value_objects.knowledge import IngestStatus
from src.domain.value_objects.tax_original import TaxHandoffOriginal


class TaxPacketUnavailable(RuntimeError):
    """불변 준비본의 저장을 확인하지 못했습니다. 완료 기록으로 바꾸지 않습니다."""

    def __init__(self, code: str = "tax_packet_storage_unavailable") -> None:
        if code not in {"tax_packet_storage_unavailable", "tax_packet_preparation_pending"}:
            raise ValueError("unsupported tax packet availability code")
        self.code = code
        super().__init__(code)


def _reference(value: str) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > 500
        or not value.isprintable()
    ):
        raise InvalidValue("packet references must be bounded non-empty strings")
    return value.strip()


def _digest(value: str) -> str:
    if not isinstance(value, str):
        raise InvalidValue("packet digest must be a SHA-256 string")
    return validate_digest(value)


def _aware(value: datetime) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValue("packet evidence times must be timezone-aware")


def _kinds(values: tuple[str, ...]) -> tuple[str, ...]:
    if not isinstance(values, tuple):
        raise InvalidValue("evidence kinds must be an immutable tuple")
    normalized = tuple(_reference(value) for value in values)
    if len(set(normalized)) != len(normalized):
        raise InvalidValue("evidence kind identifiers cannot repeat")
    return tuple(sorted(normalized))


@dataclass(frozen=True)
class TaxHandoffRecipient:
    recipient_ref: str
    store_id: str
    display_name: str
    created_by: str
    created_at: datetime
    revoked_at: datetime | None = None

    def __post_init__(self) -> None:
        for name in ("recipient_ref", "store_id", "display_name", "created_by"):
            object.__setattr__(self, name, _reference(getattr(self, name)))
        if len(self.display_name) > 200:
            raise InvalidValue("recipient name exceeds its limit")
        _aware(self.created_at)
        if self.revoked_at is not None:
            _aware(self.revoked_at)
            if self.revoked_at < self.created_at:
                raise InvalidValue("recipient revocation precedes creation")


@dataclass(frozen=True)
class TaxHandoffEvidencePolicy:
    policy_ref: str
    store_id: str
    period_start: date
    period_end: date
    required_kinds: tuple[str, ...]
    approval_valid_for_seconds: int
    created_by: str
    created_at: datetime

    def __post_init__(self) -> None:
        for name in ("policy_ref", "store_id", "created_by"):
            object.__setattr__(self, name, _reference(getattr(self, name)))
        if any(
            not isinstance(day, date) or isinstance(day, datetime)
            for day in (self.period_start, self.period_end)
        ):
            raise InvalidValue("evidence policy periods must be dates")
        validate_period(self.period_start, self.period_end)
        object.__setattr__(self, "required_kinds", _kinds(self.required_kinds))
        if len(self.required_kinds) > 128 or any(len(kind) > 64 for kind in self.required_kinds):
            raise InvalidValue("evidence policy exceeds its bounded kind list")
        if (
            isinstance(self.approval_valid_for_seconds, bool)
            or not isinstance(self.approval_valid_for_seconds, int)
            or not 60 <= self.approval_valid_for_seconds <= 604800
        ):
            raise InvalidValue("approval validity must be between one minute and seven days")
        _aware(self.created_at)


@dataclass(frozen=True)
class TaxHandoffEvidenceLinkChange:
    change_ref: str
    store_id: str
    link_ref: str
    version: int
    active: bool
    reason: str
    changed_by: str
    changed_at: datetime

    def __post_init__(self) -> None:
        for name in ("change_ref", "store_id", "link_ref", "changed_by"):
            object.__setattr__(self, name, _reference(getattr(self, name)))
        if type(self.version) is not int or not 1 <= self.version <= 2_147_483_647:
            raise InvalidValue("evidence change version must be a positive bounded integer")
        if type(self.active) is not bool:
            raise InvalidValue("evidence change state must be a boolean")
        if not isinstance(self.reason, str) or not self.reason.strip() or len(self.reason) > 1000:
            raise InvalidValue("evidence changes require a bounded reason")
        object.__setattr__(self, "reason", self.reason.strip())
        _aware(self.changed_at)


@dataclass(frozen=True)
class TaxHandoffEvidenceLink:
    link_ref: str
    store_id: str
    track_id: str
    kind_key: str
    period_start: date
    period_end: date
    created_by: str
    created_at: datetime
    latest_change: TaxHandoffEvidenceLinkChange | None = None

    def __post_init__(self) -> None:
        for name in ("link_ref", "store_id", "track_id", "kind_key", "created_by"):
            object.__setattr__(self, name, _reference(getattr(self, name)))
        if len(self.kind_key) > 64:
            raise InvalidValue("evidence kind exceeds its limit")
        if any(
            not isinstance(day, date) or isinstance(day, datetime)
            for day in (self.period_start, self.period_end)
        ):
            raise InvalidValue("evidence link periods must be dates")
        validate_period(self.period_start, self.period_end)
        _aware(self.created_at)
        if self.latest_change is not None:
            change = self.latest_change
            if not isinstance(change, TaxHandoffEvidenceLinkChange) or (
                change.store_id,
                change.link_ref,
            ) != (self.store_id, self.link_ref):
                raise InvalidValue("evidence change is outside its original link")
            if change.changed_at < self.created_at:
                raise InvalidValue("evidence change precedes its original link")

    @property
    def active(self) -> bool:
        return self.latest_change is None or self.latest_change.active

    @property
    def version(self) -> int:
        return 0 if self.latest_change is None else self.latest_change.version


def apply_evidence_link_change(
    link: TaxHandoffEvidenceLink, change: TaxHandoffEvidenceLinkChange
) -> TaxHandoffEvidenceLink:
    if (change.store_id, change.link_ref) != (link.store_id, link.link_ref):
        raise IllegalTransition("evidence change targets another link")
    if change.version != link.version + 1 or change.active == link.active:
        raise IllegalTransition("evidence link changed; reload its current version")
    latest_at = link.created_at if link.latest_change is None else link.latest_change.changed_at
    if change.changed_at < latest_at:
        raise IllegalTransition("evidence change precedes its current version")
    return replace(link, latest_change=change)


def tax_evidence_revision(
    *,
    tenant_id: str,
    store_id: str,
    period_start: date,
    period_end: date,
    links: tuple[TaxHandoffEvidenceLink, ...],
) -> str:
    tenant_id, store_id = _reference(tenant_id), _reference(store_id)
    validate_period(period_start, period_end)
    if (
        not isinstance(links, tuple)
        or len(links) > 1000
        or any(not isinstance(link, TaxHandoffEvidenceLink) for link in links)
    ):
        raise InvalidValue("evidence links must be an immutable bounded tuple")
    if any(
        (link.store_id, link.period_start, link.period_end) != (store_id, period_start, period_end)
        for link in links
    ):
        raise InvalidValue("evidence revision contains another store or period")
    if len({link.link_ref for link in links}) != len(links) or len(
        {(link.track_id, link.kind_key) for link in links}
    ) != len(links):
        raise InvalidValue("evidence revision contains duplicate links")
    return canonical_payload_hash(
        {
            "schema": "tax-evidence-revision-v1",
            "tenant_id": tenant_id,
            "store_id": store_id,
            "period_start": period_start.isoformat(),
            "period_end": period_end.isoformat(),
            "links": [
                {
                    "link_ref": link.link_ref,
                    "track_id": link.track_id,
                    "kind_key": link.kind_key,
                    "version": link.version,
                    "active": link.active,
                    "change_ref": None
                    if link.latest_change is None
                    else link.latest_change.change_ref,
                }
                for link in sorted(links, key=lambda value: value.link_ref)
            ],
        }
    )


@dataclass(frozen=True)
class DocumentEvidence:
    document_ref: str
    revision_ref: str
    original_sha256: str
    manifest_sha256: str
    kind_keys: tuple[str, ...]

    def __post_init__(self) -> None:
        for name in ("document_ref", "revision_ref"):
            object.__setattr__(self, name, _reference(getattr(self, name)))
        for name in ("original_sha256", "manifest_sha256"):
            object.__setattr__(self, name, _digest(getattr(self, name)))
        object.__setattr__(self, "kind_keys", _kinds(self.kind_keys))
        if not self.kind_keys:
            raise InvalidValue("a document must identify its evidence kinds")


@dataclass(frozen=True)
class TaxHandoffPacket:
    packet_ref: str
    tenant_id: str
    store_id: str
    recipient_ref: str
    policy_ref: str
    period_start: date
    period_end: date
    content: bytes
    required_kinds: tuple[str, ...]
    documents: tuple[DocumentEvidence, ...]
    prepared_at: datetime
    source_gaps: tuple[str, ...] = ()
    evidence_revision: str | None = None

    def __post_init__(self) -> None:
        for name in ("packet_ref", "tenant_id", "store_id", "recipient_ref", "policy_ref"):
            object.__setattr__(self, name, _reference(getattr(self, name)))
        if self.evidence_revision is not None:
            object.__setattr__(self, "evidence_revision", _digest(self.evidence_revision))
        _aware(self.prepared_at)
        if any(
            not isinstance(day, date) or isinstance(day, datetime)
            for day in (self.period_start, self.period_end)
        ):
            raise InvalidValue("packet periods must be dates")
        validate_period(self.period_start, self.period_end)
        if self.period_end > kst_date(self.prepared_at):
            raise InvalidValue("packet period cannot include future days")
        if not isinstance(self.content, bytes) or not self.content:
            raise InvalidValue("prepared content must be non-empty immutable bytes")
        object.__setattr__(self, "required_kinds", _kinds(self.required_kinds))
        object.__setattr__(self, "source_gaps", _kinds(self.source_gaps))
        if not isinstance(self.documents, tuple) or any(
            not isinstance(item, DocumentEvidence) for item in self.documents
        ):
            raise InvalidValue("packet documents must be an immutable evidence tuple")
        if len({item.document_ref for item in self.documents}) != len(self.documents):
            raise InvalidValue("a packet cannot mix multiple revisions of the same document")
        object.__setattr__(
            self, "documents", tuple(sorted(self.documents, key=lambda d: d.document_ref))
        )

    @property
    def content_sha256(self) -> str:
        return sha256(self.content).hexdigest()

    @property
    def missing_kinds(self) -> tuple[str, ...]:
        covered = {kind for document in self.documents for kind in document.kind_keys}
        return tuple(kind for kind in self.required_kinds if kind not in covered)

    @property
    def fingerprint(self) -> str:
        payload = {
            "schema": "tax-handoff-packet-v1",
            "packet_ref": self.packet_ref,
            "tenant_id": self.tenant_id,
            "store_id": self.store_id,
            "recipient_ref": self.recipient_ref,
            "policy_ref": self.policy_ref,
            "period_start": self.period_start.isoformat(),
            "period_end": self.period_end.isoformat(),
            "content_sha256": self.content_sha256,
            "required_kinds": self.required_kinds,
            "source_gaps": self.source_gaps,
            "documents": [asdict(document) for document in self.documents],
        }
        if self.evidence_revision is not None:
            payload["schema"] = "tax-handoff-packet-v2"
            payload["evidence_revision"] = self.evidence_revision
        return canonical_payload_hash(payload)


def prepare_packet(
    *,
    packet_ref: str,
    tenant_id: str,
    store_id: str,
    recipient_ref: str,
    policy_ref: str,
    period_start: date,
    period_end: date,
    content: bytes,
    required_kinds: tuple[str, ...],
    documents: tuple[DocumentEvidence, ...],
    now: datetime,
    source_gaps: tuple[str, ...] = (),
    evidence_revision: str | None = None,
) -> TaxHandoffPacket:
    return TaxHandoffPacket(
        packet_ref,
        tenant_id,
        store_id,
        recipient_ref,
        policy_ref,
        period_start,
        period_end,
        content,
        required_kinds,
        documents,
        now,
        source_gaps,
        evidence_revision,
    )


def assert_packet_evidence_current(
    packet: TaxHandoffPacket, links: tuple[TaxHandoffEvidenceLink, ...]
) -> None:
    assert_evidence_selection_current(
        tenant_id=packet.tenant_id,
        store_id=packet.store_id,
        period_start=packet.period_start,
        period_end=packet.period_end,
        documents=packet.documents,
        evidence_revision=packet.evidence_revision,
        links=links,
    )


def assert_evidence_selection_current(
    *,
    tenant_id: str,
    store_id: str,
    period_start: date,
    period_end: date,
    documents: tuple[DocumentEvidence, ...],
    evidence_revision: str | None,
    links: tuple[TaxHandoffEvidenceLink, ...],
) -> None:
    revision = tax_evidence_revision(
        tenant_id=tenant_id,
        store_id=store_id,
        period_start=period_start,
        period_end=period_end,
        links=links,
    )
    selected = {(link.track_id, link.kind_key) for link in links if link.active}
    packaged = {
        (document.revision_ref, kind) for document in documents for kind in document.kind_keys
    }
    if (
        selected != packaged
        or (evidence_revision is not None and evidence_revision != revision)
        or (evidence_revision is None and any(link.latest_change is not None for link in links))
    ):
        raise IllegalTransition("tax evidence changed; prepare a new packet revision")


@dataclass(frozen=True)
class PacketApproval:
    approval_ref: str
    packet_fingerprint: str
    approver_ref: str
    approved_at: datetime
    expires_at: datetime

    def __post_init__(self) -> None:
        for name in ("approval_ref", "approver_ref"):
            object.__setattr__(self, name, _reference(getattr(self, name)))
        object.__setattr__(self, "packet_fingerprint", _digest(self.packet_fingerprint))
        _aware(self.approved_at)
        _aware(self.expires_at)
        if self.expires_at <= self.approved_at:
            raise InvalidValue("packet approval must have a positive validity window")


def approve_packet(
    packet: TaxHandoffPacket,
    *,
    approval_ref: str,
    approver_ref: str,
    expected_fingerprint: str,
    now: datetime,
    expires_at: datetime,
) -> PacketApproval:
    _aware(now)
    if now < packet.prepared_at or _digest(expected_fingerprint) != packet.fingerprint:
        raise IllegalTransition("packet approval must bind the displayed prepared version")
    if packet.missing_kinds or packet.source_gaps:
        raise IllegalTransition("required evidence is still missing")
    return PacketApproval(approval_ref, packet.fingerprint, approver_ref, now, expires_at)


@dataclass(frozen=True)
class OwnerHandoverReceipt:
    report_ref: str
    packet_ref: str
    packet_fingerprint: str
    approval_ref: str
    owner_ref: str
    handed_over_at: datetime
    reported_at: datetime

    def __post_init__(self) -> None:
        for name in ("report_ref", "packet_ref", "approval_ref", "owner_ref"):
            object.__setattr__(self, name, _reference(getattr(self, name)))
        object.__setattr__(self, "packet_fingerprint", _digest(self.packet_fingerprint))
        _aware(self.handed_over_at)
        _aware(self.reported_at)
        if self.reported_at < self.handed_over_at:
            raise InvalidValue("a handover cannot be reported before it happened")

    @property
    def provider_receipt(self) -> bool:
        return False

    @property
    def recipient_acknowledged(self) -> bool:
        return False

    @property
    def professional_review_done(self) -> bool:
        return False

    @property
    def external_effect_count(self) -> int:
        return 0


def record_owner_handover(
    packet: TaxHandoffPacket,
    approval: PacketApproval,
    *,
    report_ref: str,
    owner_ref: str,
    expected_fingerprint: str,
    handed_over_at: datetime,
    now: datetime,
) -> OwnerHandoverReceipt:
    _aware(now)
    _aware(handed_over_at)
    if (
        _digest(expected_fingerprint) != packet.fingerprint
        or approval.packet_fingerprint != packet.fingerprint
    ):
        raise IllegalTransition("handover must use the approved recipient and exact prepared bytes")
    if (
        approval.approved_at < packet.prepared_at
        or now >= approval.expires_at
        or not approval.approved_at <= handed_over_at <= now
    ):
        raise IllegalTransition("handover requires a current approval and ordered evidence times")
    return OwnerHandoverReceipt(
        _reference(report_ref),
        packet.packet_ref,
        packet.fingerprint,
        approval.approval_ref,
        _reference(owner_ref),
        handed_over_at,
        now,
    )


@dataclass(frozen=True)
class TaxHandoffDocumentChoice:
    track_id: str
    store_id: str | None
    document_ref: str
    title: str
    uploaded_at: datetime
    original_sha256: str
    manifest_sha256: str


@dataclass(frozen=True)
class TaxHandoffSavedPacket:
    tenant_id: str
    store_id: str
    packet_ref: str
    recipient_ref: str
    policy_ref: str
    period_start: date
    period_end: date
    fingerprint: str
    content_sha256: str
    byte_size: int
    prepared_at: datetime
    stored_at: datetime | None
    storage_state: Literal["pending", "ready"]
    required_kinds: tuple[str, ...]
    missing_kinds: tuple[str, ...]
    source_gaps: tuple[str, ...]
    restriction: (
        Literal["recipient_revoked", "policy_changed", "source_unavailable", "evidence_changed"]
        | None
    )
    latest_approval: PacketApproval | None
    latest_owner_report: OwnerHandoverReceipt | None
    evidence_revision: str | None = None


@dataclass(frozen=True)
class TaxHandoffUpload:
    track_id: str
    store_id: str | None
    title: str
    uploaded_at: datetime
    ingest_status: IngestStatus


@dataclass(frozen=True)
class TaxHandoffWorkspace:
    tenant_id: str
    store_id: str
    period_start: date
    period_end: date
    observed_at: datetime
    recipients: tuple[TaxHandoffRecipient, ...]
    policy: TaxHandoffEvidencePolicy | None
    documents: tuple[TaxHandoffDocumentChoice, ...]
    links: tuple[TaxHandoffEvidenceLink, ...]
    packets: tuple[TaxHandoffSavedPacket, ...]
    evidence_revision: str | None = None
    uploads: tuple[TaxHandoffUpload, ...] = ()
    originals: tuple[TaxHandoffOriginal, ...] = ()
