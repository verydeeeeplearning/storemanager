"""Human confirmation is bound to retained reviewed work, never model claims."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime
from hashlib import sha256
from uuid import UUID

from src.domain.entities.manager_intent import intent_json_metadata
from src.domain.entities.manager_intent_acceptance import ManagerAgentAcceptedIntentSnapshot
from src.domain.errors import InvalidValue


def manager_completion_contract_hash(snapshot: ManagerAgentAcceptedIntentSnapshot) -> str:
    if not isinstance(snapshot, ManagerAgentAcceptedIntentSnapshot):
        raise InvalidValue("human confirmation requires native accepted work")
    values = {
        "schema": "manager_completion_confirmation.v1",
        "snapshot_id": snapshot.snapshot_id,
        "review_hash": snapshot.review_hash,
        "reviewed_payload": asdict(snapshot.reviewed_payload),
    }
    encoded = json.dumps(
        values,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
        default=intent_json_metadata,
    )
    return sha256(encoded.encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class ManagerAgentHumanAttestation:
    attestation_id: str
    tenant_id: str
    store_id: str
    case_id: str
    accepted_snapshot_id: str
    contract_hash: str
    case_version: int
    confirmed: bool
    actor_id: str
    evidence_ref: str
    recorded_at: datetime
    expires_at: datetime

    def __post_init__(self) -> None:
        for field in (
            "attestation_id",
            "tenant_id",
            "store_id",
            "case_id",
            "accepted_snapshot_id",
            "actor_id",
        ):
            try:
                UUID(getattr(self, field))
            except (TypeError, ValueError, AttributeError) as exc:
                raise InvalidValue(f"human confirmation {field} must be a UUID") from exc
        if not isinstance(self.contract_hash, str) or not re.fullmatch(
            r"[0-9a-f]{64}", self.contract_hash
        ):
            raise InvalidValue("human confirmation needs its exact contract hash")
        if type(self.confirmed) is not bool:
            raise InvalidValue("human confirmation must be an explicit boolean")
        if type(self.case_version) is not int or self.case_version < 1:
            raise InvalidValue("human confirmation needs the reviewed Case version")
        if self.evidence_ref != f"manager-completion-attestation:{self.attestation_id}":
            raise InvalidValue("human confirmation evidence is server-owned")
        for field in ("recorded_at", "expires_at"):
            value = getattr(self, field)
            if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
                raise InvalidValue("human confirmation timestamps must be timezone-aware")
        if self.expires_at <= self.recorded_at:
            raise InvalidValue("human confirmation needs a live retention window")


@dataclass(frozen=True, slots=True)
class ManagerCompletionReview:
    case_id: str
    store_id: str
    accepted_snapshot_id: str
    contract_hash: str
    case_version: int
    completion_conditions: tuple[str, ...]
    human_confirmation_required: bool
    latest_confirmation: ManagerAgentHumanAttestation | None
