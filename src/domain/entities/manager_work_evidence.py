"""Finite private observations for planning, separate from source-change events/authority."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime
from hashlib import sha256

from src.domain.entities.manager_next_action import ManagerActionBasis
from src.domain.entities.manager_responsibility import ManagerWorkScope, _aware, _integer, _uuid
from src.domain.errors import InvalidValue
from src.domain.services.manager_workload_catalog import MANAGER_WORKLOAD_ROUTES


def work_evidence_digest(
    scope: ManagerWorkScope, business_date: date | None, projection_json: str
) -> str:
    return sha256(
        json.dumps(
            [
                scope.tenant_id,
                scope.store_id,
                business_date.isoformat() if business_date else None,
                projection_json,
            ],
            separators=(",", ":"),
        ).encode()
    ).hexdigest()


@dataclass(frozen=True, slots=True)
class ManagerWorkEvidenceSnapshot:
    evidence_id: str
    scope: ManagerWorkScope
    conversation_id: str
    message_id: str
    owner_actor_id: str
    claim_generation: int
    item_index: int
    version: int
    input_sha256: str
    feature_id: str
    business_date: date | None
    source_sha256: str
    projection_json: str = field(repr=False)
    observed_at: datetime
    expires_at: datetime

    def __post_init__(self) -> None:
        for name in ("evidence_id", "conversation_id", "message_id", "owner_actor_id"):
            _uuid(getattr(self, name), name)
        if (
            not isinstance(self.scope, ManagerWorkScope)
            or self.feature_id not in MANAGER_WORKLOAD_ROUTES
        ):
            raise InvalidValue("work evidence requires an explicit supported scope/workload")
        _integer(self.claim_generation, "claim generation")
        _integer(self.item_index, "item index", 0)
        _integer(self.version, "evidence version")
        if self.item_index >= 20 or (
            self.business_date is not None and type(self.business_date) is not date
        ):
            raise InvalidValue("work evidence requires a bounded item and calendar date")
        if len(self.input_sha256) != 64 or any(
            c not in "0123456789abcdef" for c in self.input_sha256
        ):
            raise InvalidValue("work evidence requires its canonical private input hash")
        try:
            projection = json.loads(self.projection_json)
            canonical = json.dumps(
                projection,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            )
        except (TypeError, ValueError, RecursionError):
            raise InvalidValue("work evidence must be finite canonical source JSON") from None
        if (
            canonical != self.projection_json
            or len(canonical.encode()) > 49152
            or not isinstance(projection, dict)
            or projection.get("schema_version") != "manager-work-context.v1"
            or projection.get("feature_id") != self.feature_id
            or projection.get("business_capability_ref")
            != MANAGER_WORKLOAD_ROUTES[self.feature_id].business_capability_ref
            or self.source_sha256
            != work_evidence_digest(self.scope, self.business_date, self.projection_json)
        ):
            raise InvalidValue("work evidence differs from its canonical source projection")
        _aware(self.observed_at, "evidence observation")
        _aware(self.expires_at, "evidence expiry")
        if self.expires_at <= self.observed_at:
            raise InvalidValue("work evidence requires finite live retention")

    @property
    def reference(self) -> str:
        return f"manager-work-evidence:{self.evidence_id}"

    @property
    def basis(self) -> ManagerActionBasis:
        return ManagerActionBasis(self.reference, self.version, self.observed_at, self.expires_at)
