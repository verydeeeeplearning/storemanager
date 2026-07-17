"""Immutable A1 contact preview for F09; this module performs no delivery."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from src.domain.entities.incident import Incident, IncidentState
from src.domain.errors import IllegalTransition, InvalidValue
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.value_objects.approval import ApprovalContract

_REF = re.compile(r"^[a-z][a-z0-9_-]{1,31}:[A-Za-z0-9._:/-]{1,480}$")


class IncidentContactChannel(StrEnum):
    KAKAO = "kakao"
    SMS = "sms"
    AUTOMATED_CALL = "automated_call"


@dataclass(frozen=True)
class IncidentContactTarget:
    role: str
    subject_ref: str
    consent_or_contract_ref: str
    last_confirmed_at: datetime

    def __post_init__(self) -> None:
        if not self.role or len(self.role) > 100 or not self.role.isascii():
            raise InvalidValue("incident contact role must be a canonical code")
        for value, label in (
            (self.subject_ref, "subject_ref"),
            (self.consent_or_contract_ref, "consent_or_contract_ref"),
        ):
            if not _REF.fullmatch(value):
                raise InvalidValue(f"{label} must be an opaque reference")
        if self.last_confirmed_at.tzinfo is None or self.last_confirmed_at.utcoffset() is None:
            raise InvalidValue("contact confirmation time must be timezone-aware")


@dataclass(frozen=True)
class IncidentContactPreview:
    incident_id: str
    incident_version: int
    channel: IncidentContactChannel
    targets: tuple[IncidentContactTarget, ...]
    immutable_summary_ref: str
    execute_before: datetime
    payload_hash: str
    risk_tier: Literal[ActionRiskTier.R3] = ActionRiskTier.R3
    approval_contract: Literal[ApprovalContract.A1] = ApprovalContract.A1
    execution_status: Literal["approval_required"] = "approval_required"

    @property
    def external_effect_performed(self) -> Literal[False]:
        return False


def prepare_incident_contact_preview(
    incident: Incident,
    *,
    channel: IncidentContactChannel,
    targets: tuple[IncidentContactTarget, ...],
    immutable_summary_ref: str,
    execute_before: datetime,
    now: datetime,
) -> IncidentContactPreview:
    """Freeze one bounded contact payload without staging approval or outbox rows."""

    if incident.state is IncidentState.RESOLVED:
        raise IllegalTransition("resolved incident cannot prepare an external contact")
    if not targets or len(targets) > 20:
        raise InvalidValue("incident contact bundle requires 1..20 targets")
    if len({target.subject_ref for target in targets}) != len(targets):
        raise InvalidValue("incident contact targets must be unique")
    if not immutable_summary_ref.startswith("redacted:") or not _REF.fullmatch(
        immutable_summary_ref
    ):
        raise InvalidValue("incident contact summary must be a redacted opaque reference")
    for value, label in ((now, "now"), (execute_before, "execute_before")):
        if value.tzinfo is None or value.utcoffset() is None:
            raise InvalidValue(f"{label} must be timezone-aware")
    if execute_before <= now:
        raise InvalidValue("incident contact preview must expire in the future")
    if any(target.last_confirmed_at > now for target in targets):
        raise InvalidValue("contact confirmation cannot be in the future")

    payload = {
        "approval_contract": ApprovalContract.A1.value,
        "channel": channel.value,
        "execute_before": execute_before.astimezone(UTC).isoformat(),
        "immutable_summary_ref": immutable_summary_ref,
        "incident_id": incident.incident_id,
        "incident_version": incident.version,
        "risk_tier": ActionRiskTier.R3.value,
        "targets": [
            {
                "consent_or_contract_ref": target.consent_or_contract_ref,
                "last_confirmed_at": target.last_confirmed_at.astimezone(UTC).isoformat(),
                "role": target.role,
                "subject_ref": target.subject_ref,
            }
            for target in targets
        ],
    }
    payload_hash = hashlib.sha256(
        json.dumps(
            payload,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    return IncidentContactPreview(
        incident_id=incident.incident_id,
        incident_version=incident.version,
        channel=channel,
        targets=targets,
        immutable_summary_ref=immutable_summary_ref,
        execute_before=execute_before,
        payload_hash=payload_hash,
    )


__all__ = [
    "IncidentContactChannel",
    "IncidentContactPreview",
    "IncidentContactTarget",
    "prepare_incident_contact_preview",
]
