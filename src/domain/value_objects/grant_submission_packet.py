"""Ref-only final submission review; source authority and current file reads belong to ports.

These values describe an admitted application specification and a prepared packet. They
do not establish that an input came from an official source: the admitting reader owns
that check. None means a section has not been read; an explicit empty tuple means the
admitted source requires no items. Eligibility evidence is not an application form.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime
from hashlib import sha256
from typing import Literal
from uuid import UUID

from src.domain.errors import IllegalTransition, InvalidValue

FINAL_PACKET_ACKNOWLEDGEMENTS = frozenset(
    {
        "final_application_facts_checked",
        "required_documents_checked",
        "recipient_and_privacy_checked",
        "manual_submission_by_user",
    }
)


def _identifier(value: str) -> None:
    if not isinstance(value, str) or re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,99}", value) is None:
        raise InvalidValue("application item identifier is invalid")


def _digest(value: str) -> None:
    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
        raise InvalidValue("application version must be a sha256 digest")


def _ref(value: str, prefix: str) -> None:
    if (
        not isinstance(value, str)
        or not value.startswith(prefix)
        or not len(prefix) < len(value) <= 500
        or re.fullmatch(r"[A-Za-z0-9._:/-]+", value) is None
    ):
        raise InvalidValue("application reference is invalid")


def _tuple(value: tuple, maximum: int) -> None:
    if not isinstance(value, tuple) or len(value) > maximum:
        raise InvalidValue("application items must be a bounded immutable tuple")


@dataclass(frozen=True, slots=True)
class ApplicationField:
    field_id: str
    label: str
    required: bool

    def __post_init__(self) -> None:
        _identifier(self.field_id)
        if not isinstance(self.label, str) or not self.label.strip() or len(self.label) > 200:
            raise InvalidValue("application field label is invalid")
        if type(self.required) is not bool:
            raise InvalidValue("application required flag must be known")


@dataclass(frozen=True, slots=True)
class ApplicationSourcePin:
    source_ref: str
    content_sha256: str
    provenance: Literal["official_source", "user_recorded"]

    def __post_init__(self) -> None:
        _ref(self.source_ref, "application-source:")
        _digest(self.content_sha256)
        if self.provenance not in {"official_source", "user_recorded"}:
            raise InvalidValue("application source provenance is invalid")


@dataclass(frozen=True, slots=True)
class ApplicationRequirements:
    source_version: str
    source_pin: ApplicationSourcePin | None = None
    form_ref: str | None = None
    fields: tuple[ApplicationField, ...] | None = None
    required_documents: tuple[str, ...] | None = None
    destination_ref: str | None = None
    privacy_terms_ref: str | None = None

    def __post_init__(self) -> None:
        _digest(self.source_version)
        if self.source_pin is not None and not isinstance(self.source_pin, ApplicationSourcePin):
            raise InvalidValue("application source pin is invalid")
        for value, prefix in (
            (self.form_ref, "application-form:"),
            (self.destination_ref, "application-destination:"),
            (self.privacy_terms_ref, "application-privacy:"),
        ):
            if value is not None:
                _ref(value, prefix)
        if self.fields is not None:
            _tuple(self.fields, 100)
            if any(not isinstance(item, ApplicationField) for item in self.fields):
                raise InvalidValue("application form fields are invalid")
            if len({item.field_id for item in self.fields}) != len(self.fields):
                raise InvalidValue("application form fields must be unique")
        if self.required_documents is not None:
            _tuple(self.required_documents, 20)
            for item in self.required_documents:
                _identifier(item)
            if len(set(self.required_documents)) != len(self.required_documents):
                raise InvalidValue("required document items must be unique")

    @property
    def digest(self) -> str:
        return sha256(
            json.dumps(
                asdict(self), sort_keys=True, ensure_ascii=False, separators=(",", ":")
            ).encode()
        ).hexdigest()


@dataclass(frozen=True, slots=True)
class PacketField:
    field_id: str
    value_ref: str

    def __post_init__(self) -> None:
        _identifier(self.field_id)
        _ref(self.value_ref, "application-value:")


@dataclass(frozen=True, slots=True)
class PacketAttachment:
    document_id: str
    document_ref: str
    content_sha256: str
    manifest_digest: str

    def __post_init__(self) -> None:
        _identifier(self.document_id)
        _ref(self.document_ref, "document:approved:")
        _digest(self.content_sha256)
        _digest(self.manifest_digest)


@dataclass(frozen=True, slots=True)
class SubmissionPacketReview:
    tenant_id: str
    store_id: str
    case_id: str
    case_version: int
    artifact_version: int
    source_version: str
    requirements_digest: str
    packet_digest: str
    actor_id: str
    reviewed_at: datetime
    automatic_submission: Literal[False] = False


@dataclass(frozen=True, slots=True)
class SubmissionPacket:
    tenant_id: str
    store_id: str
    case_id: str
    case_version: int
    artifact_version: int
    source_version: str
    requirements: ApplicationRequirements
    fields: tuple[PacketField, ...]
    attachments: tuple[PacketAttachment, ...]

    def __post_init__(self) -> None:
        for value in (self.tenant_id, self.store_id, self.case_id):
            try:
                if str(UUID(value)) != value:
                    raise ValueError
            except (ValueError, TypeError, AttributeError) as exc:
                raise InvalidValue("submission packet scope must use canonical UUIDs") from exc
        for version in (self.case_version, self.artifact_version):
            if type(version) is not int or version < 1:
                raise InvalidValue("submission packet versions must be positive integers")
        _digest(self.source_version)
        if not isinstance(self.requirements, ApplicationRequirements):
            raise InvalidValue("submission packet requires an admitted application specification")
        _tuple(self.fields, 100)
        _tuple(self.attachments, 20)
        if any(not isinstance(item, PacketField) for item in self.fields):
            raise InvalidValue("submission packet field is invalid")
        if any(not isinstance(item, PacketAttachment) for item in self.attachments):
            raise InvalidValue("submission packet attachment is invalid")
        if len({item.field_id for item in self.fields}) != len(self.fields):
            raise InvalidValue("submission packet fields must be unique")
        if len({item.document_id for item in self.attachments}) != len(self.attachments):
            raise InvalidValue("submission packet document items must be unique")
        admitted = {item.field_id for item in (self.requirements.fields or ())}
        if any(item.field_id not in admitted for item in self.fields):
            raise InvalidValue("submission packet field is outside the admitted form")

    @property
    def missing_items(self) -> tuple[str, ...]:
        if self.requirements.source_version != self.source_version:
            return ("source_version",)
        missing: list[str] = []
        requirements = self.requirements
        if requirements.source_pin is None:
            missing.append("requirements_source")
        elif requirements.source_pin.provenance != "official_source":
            missing.append("official_requirements_source")
        if requirements.form_ref is None or requirements.fields is None:
            missing.append("official_form")
        else:
            filled = {item.field_id for item in self.fields}
            missing.extend(
                f"field:{item.field_id}"
                for item in requirements.fields
                if item.required and item.field_id not in filled
            )
        if requirements.required_documents is None:
            missing.append("required_documents")
        else:
            attached = {item.document_id for item in self.attachments}
            missing.extend(
                f"document:{item}"
                for item in requirements.required_documents
                if item not in attached
            )
        if requirements.destination_ref is None:
            missing.append("destination")
        if requirements.privacy_terms_ref is None:
            missing.append("privacy_terms")
        return tuple(missing)

    @property
    def ready_for_final_review(self) -> bool:
        return not self.missing_items

    @property
    def digest(self) -> str:
        # Tuple order in source specifications is meaningful. Prepared item ordering is not.
        payload = asdict(self)
        payload["fields"] = sorted(payload["fields"], key=lambda item: item["field_id"])
        payload["attachments"] = sorted(
            payload["attachments"], key=lambda item: item["document_id"]
        )
        return sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
        ).hexdigest()

    @property
    def external_effect_count(self) -> Literal[0]:
        return 0

    def review(
        self,
        *,
        expected_digest: str,
        actor_id: str,
        reviewed_at: datetime,
        acknowledgements: frozenset[str],
    ) -> SubmissionPacketReview:
        if not self.ready_for_final_review or expected_digest != self.digest:
            raise IllegalTransition("final review requires the complete current submission packet")
        if not isinstance(actor_id, str) or not actor_id.strip() or len(actor_id) > 200:
            raise InvalidValue("submission packet reviewer is invalid")
        if reviewed_at.tzinfo is None or reviewed_at.utcoffset() is None:
            raise InvalidValue("submission packet review time must be timezone-aware")
        if (
            not isinstance(acknowledgements, frozenset)
            or acknowledgements != FINAL_PACKET_ACKNOWLEDGEMENTS
        ):
            raise InvalidValue("final submission packet requires all four human confirmations")
        return SubmissionPacketReview(
            self.tenant_id,
            self.store_id,
            self.case_id,
            self.case_version,
            self.artifact_version,
            self.source_version,
            self.requirements.digest,
            self.digest,
            actor_id,
            reviewed_at,
        )
